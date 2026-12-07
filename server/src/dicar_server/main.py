import asyncio
import logging
import secrets
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from prometheus_client import CollectorRegistry, Counter, Gauge, generate_latest
from sqlalchemy import delete, select, update
from starlette.exceptions import HTTPException as StarletteHTTPException

from dicar_server.api.routes import router as api
from dicar_server.config import Settings
from dicar_server.db.models import AuditEvent, Command, Pairing, Vehicle, VehicleState
from dicar_server.db.session import check_schema, database
from dicar_server.security.auth import bearer
from dicar_server.security.limits import Limiter
from dicar_server.web import WEB_HEADERS, mount_web
from dicar_server.ws.registry import Registry
from dicar_server.ws.routes import router as ws


async def maintenance(app):
    while True:
        await asyncio.sleep(5)
        try:
            now = time.time()
            async with app.state.sessions() as db:
                expired = (
                    await db.scalars(
                        select(Command).where(
                            Command.status.in_(["accepted", "delivered"]), Command.expires_at <= now
                        )
                    )
                ).all()
                for command in expired:
                    command.status = "expired"
                await db.execute(delete(Pairing).where(Pairing.expires_at < now - 86400))
                await db.execute(delete(Command).where(Command.created_at < now - 30 * 86400))
                await db.execute(delete(AuditEvent).where(AuditEvent.timestamp < now - 30 * 86400))
                await db.commit()
                for command in expired:
                    vehicle = await db.get(Vehicle, command.vehicle_id)
                    if vehicle and not vehicle.revoked_at:
                        await app.state.registry.publish(
                            vehicle.id,
                            vehicle.owner_id,
                            "command.result",
                            {"command_id": command.id, "status": "expired"},
                        )
        except Exception:
            logging.getLogger("dicar").error('{"event":"maintenance_failed"}')


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    engine, sessions = database(settings.database_url)

    @asynccontextmanager
    async def lifespan(app):
        # Migrations are run by the deployment's separate one-shot job.
        async with sessions() as db:
            await check_schema(db)
            await db.execute(
                update(Command)
                .where(Command.status.in_(["accepted", "delivered"]))
                .values(status="failed")
            )
            await db.commit()
        task = asyncio.create_task(maintenance(app))
        try:
            yield
        finally:
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                pass
            for vid in list(app.state.registry.cars):
                await app.state.registry.disconnect(vid)
            await engine.dispose()

    app = FastAPI(
        title="DiCar Remote",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.development else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.development else None,
    )
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessions = sessions
    app.state.registry = Registry(sessions, settings)
    app.state.limiter = Limiter()
    metrics = CollectorRegistry()
    app.state.auth_failures = Counter("dicar_auth_failures", "Failed logins", registry=metrics)
    app.state.pairing_outcomes = Counter("dicar_pairings_completed", "Pairings", registry=metrics)
    app.state.command_outcomes = Counter(
        "dicar_command_outcomes", "Results", ["status"], registry=metrics
    )
    sockets = Gauge("dicar_active_sockets", "Active sockets", registry=metrics)
    age = Gauge("dicar_state_max_age_seconds", "Maximum snapshot receive age", registry=metrics)

    @app.middleware("http")
    async def request_metadata(request: Request, call_next):
        request_id = secrets.token_hex(16)
        # Bound HTTP bodies without trusting Content-Length; never log bodies or URLs.
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 32768:
                return JSONResponse({"error": {"code": "body_too_large"}}, status_code=413)
        request._body = bytes(body)
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["Cache-Control"] = "no-store"
        if request.url.path.startswith("/app-assets/"):
            response.headers.update(WEB_HEADERS)
        logging.getLogger("dicar").info(
            '{"event":"http_request","request_id":"%s","status":%d}',
            request_id,
            response.status_code,
        )
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, error):
        return JSONResponse(
            {"error": {"code": str(error.detail)}},
            status_code=error.status_code,
            headers=error.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, error):
        return JSONResponse({"error": {"code": "invalid_request"}}, status_code=422)

    @app.exception_handler(Exception)
    async def unexpected(request, error):
        logging.getLogger("dicar").error('{"event":"request_failed"}')
        return JSONResponse({"error": {"code": "service_unavailable"}}, status_code=503)

    @app.get("/metrics", include_in_schema=False)
    async def metrics_endpoint(request: Request):
        if not secrets.compare_digest(bearer(request.headers), settings.secret_key):
            raise HTTPException(403, "operator_only")
        sockets.set(len(app.state.registry.cars) + len(app.state.registry.mobiles))
        async with sessions() as db:
            from sqlalchemy import func

            oldest = await db.scalar(select(func.min(VehicleState.received_at)))
            age.set(time.time() - oldest if oldest else 0)
        return Response(generate_latest(metrics), media_type="text/plain; version=0.0.4")

    app.include_router(api)
    app.include_router(ws)
    mount_web(app)
    return app
