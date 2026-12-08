import asyncio
import secrets
import time
from urllib.parse import urlencode, urlsplit
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.security import HTTPBearer
from pydantic import AwareDatetime
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from dicar_server.db.models import (
    AuditEvent,
    Command,
    Pairing,
    User,
    UserSession,
    Vehicle,
    VehicleCredential,
    VehicleState,
)
from dicar_server.db.session import check_schema
from dicar_server.models.protocol import (
    HEAD_UNIT_FIELDS,
    Account,
    Claim,
    CommandRequest,
    CommandResponse,
    Confirm,
    Credentials,
    DeviceCredential,
    GpsHistory,
    GpsHistorySetting,
    GpsHotspot,
    PairedVehicle,
    PairingCancelled,
    PairingClaimed,
    PairingStarted,
    PairingStatus,
    Refresh,
    Sharing,
    Snapshot,
    State,
    Temperature,
    TokenPair,
    VehicleDetail,
    VehicleProfile,
    VehicleProfileUpdate,
    VehicleSummary,
    utc,
)
from dicar_server.models.vehicle_catalog import MODELS_BY_ID, VEHICLE_MODELS, VehicleModel
from dicar_server.security.auth import (
    DUMMY_HASH,
    access,
    bearer,
    device,
    digest,
    owner,
    token,
    verify_password,
)
from dicar_server.services.gps_history import (
    GPS_QUERY_MAX_SECONDS,
    disable_gps_history,
    gps_positions,
)
from dicar_server.services.gps_hotspots import gps_hotspots
from dicar_server.services.state import shared_state, snapshot

router = APIRouter()
bearer_scheme = HTTPBearer(auto_error=False)


async def session(request: Request):
    async with request.app.state.sessions() as db:
        yield db


async def identity(request: Request, db=Depends(session), _credential=Depends(bearer_scheme)):
    return await owner(db, request.app.state.settings, bearer(request.headers))


async def owned(db, vehicle_id: str, user_id: str):
    vehicle = await db.get(Vehicle, vehicle_id)
    if not vehicle or vehicle.owner_id != user_id or vehicle.revoked_at:
        raise HTTPException(404, "vehicle_not_found")
    return vehicle


def limited(request: Request, category: str, count: int):
    limiter = request.app.state.limiter
    limiter.check(category + ":global", count * 50)
    limiter.check(category + ":" + (request.client.host if request.client else "unknown"), count)


def audit(db, actor_type, actor_id, event_type, vehicle_id=None):
    db.add(
        AuditEvent(
            actor_type=actor_type, actor_id=actor_id, event_type=event_type, vehicle_id=vehicle_id
        )
    )


def command_view(command):
    return {
        "command_id": command.id,
        "action": command.action,
        "parameters": (
            Temperature.model_validate(command.parameters).model_dump()
            if command.action == "climate.temperature"
            else command.parameters
        ),
        "status": command.status,
        "detail_code": command.detail_code,
        "created_at": utc(command.created_at),
        "expires_at": utc(command.expires_at),
    }


@router.get("/.well-known/dicar")
async def discovery(request: Request):
    settings = request.app.state.settings
    return {
        "display_name": urlsplit(settings.public_url).hostname,
        "public_url": settings.public_url,
        "api_versions": ["v1"],
        "capabilities": [
            "charging_status",
            "state",
            "climate",
            "pairing",
            "mobile_ws",
            *sorted(HEAD_UNIT_FIELDS),
            "gps_history",
        ],
        "registration_mode": "disabled",
    }


@router.get("/healthz")
async def health():
    return {"status": "ok"}


@router.get("/readyz", dependencies=[Depends(bearer_scheme)])
async def ready(request: Request, db=Depends(session)):
    if not secrets.compare_digest(bearer(request.headers), request.app.state.settings.secret_key):
        raise HTTPException(403, "operator_only")
    try:
        async with asyncio.timeout(5):
            await check_schema(db)
    except (TimeoutError, SQLAlchemyError):
        raise HTTPException(503, "database_unavailable") from None
    return {"status": "ready"}


@router.post("/v1/auth/register")
async def register(request: Request):
    limited(request, "register", 5)
    raise HTTPException(403, "registration_disabled")


@router.post("/v1/auth/login", response_model=TokenPair)
async def login(body: Credentials, request: Request, db=Depends(session)):
    limited(request, "login", 10)
    user = await db.scalar(select(User).where(User.email == body.email.strip().lower()))
    valid = await asyncio.to_thread(
        verify_password, user.password_hash if user else DUMMY_HASH, body.password
    )
    if not valid or not user or user.status != "active":
        request.app.state.auth_failures.inc()
        raise HTTPException(401, "invalid_credentials")
    refresh = token()
    record = UserSession(
        user_id=user.id, refresh_hash=digest(refresh), expires_at=time.time() + 30 * 86400
    )
    db.add(record)
    audit(db, "owner", user.id, "login")
    await db.commit()
    return {
        "access_token": access(request.app.state.settings, record),
        "refresh_token": refresh,
        "token_type": "bearer",
        "expires_in": 900,
    }


@router.post("/v1/auth/refresh", response_model=TokenPair)
async def refresh(body: Refresh, request: Request, db=Depends(session)):
    limited(request, "refresh", 30)
    fresh = token()
    result = await db.execute(
        update(UserSession)
        .where(
            UserSession.refresh_hash == digest(body.refresh_token),
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > time.time(),
        )
        .values(refresh_hash=digest(fresh))
        .returning(UserSession.id)
    )
    sid = result.scalar_one_or_none()
    if not sid:
        raise HTTPException(401, "invalid_refresh_token")
    record = await db.get(UserSession, sid)
    user = await db.get(User, record.user_id)
    if not user or user.status != "active":
        raise HTTPException(401, "account_disabled")
    await db.commit()
    return {
        "access_token": access(request.app.state.settings, record),
        "refresh_token": fresh,
        "token_type": "bearer",
        "expires_in": 900,
    }


@router.post("/v1/auth/logout", status_code=204)
async def logout(request: Request, who=Depends(identity), db=Depends(session)):
    who[1].revoked_at = time.time()
    await db.commit()
    for socket, (_, _, connection) in list(request.app.state.registry.mobiles.items()):
        if getattr(connection, "session_id", None) == who[1].id:
            await socket.close(code=4001)
    return Response(status_code=204)


@router.get("/v1/me", response_model=Account)
async def me(who=Depends(identity)):
    return {"id": who[0].id, "email": who[0].email, "registration_mode": "disabled"}


@router.post("/v1/pairings", status_code=201, response_model=PairingStarted)
async def begin_pairing(request: Request, db=Depends(session)):
    limited(request, "pairing", 5)
    count = await db.scalar(
        select(func.count())
        .select_from(Pairing)
        .where(Pairing.expires_at > time.time(), Pairing.state.in_(["pending", "claimed"]))
    )
    if count >= 1000:
        raise HTTPException(429, "too_many_active_pairings")
    qr, car = token(), token()
    record = Pairing(
        qr_hash=digest(qr),
        car_hash=digest(car),
        expires_at=time.time() + request.app.state.settings.pairing_ttl_seconds,
    )
    db.add(record)
    await db.commit()
    query = urlencode(
        {"server": request.app.state.settings.public_url, "pairing_id": record.id, "qr_secret": qr}
    )
    return {
        "pairing_id": record.id,
        "qr_secret": qr,
        "car_secret": car,
        "expires_at": utc(record.expires_at),
        "qr_uri": "dicar://pair?" + query,
    }


async def car_pairing(request, db, pairing_id):
    limited(request, "pairing_secret", 120)
    record = await db.get(Pairing, str(pairing_id))
    if not record or not secrets.compare_digest(record.car_hash, digest(bearer(request.headers))):
        raise HTTPException(401, "invalid_pairing_secret")
    if record.expires_at <= time.time() or record.state in ("cancelled", "consumed"):
        raise HTTPException(409, "pairing_unavailable")
    return record


@router.get(
    "/v1/pairings/{pairing_id}",
    response_model=PairingStatus,
    dependencies=[Depends(bearer_scheme)],
)
async def pairing_status(pairing_id: UUID, request: Request, db=Depends(session)):
    record = await car_pairing(request, db, pairing_id)
    user = await db.get(User, record.claimed_user_id) if record.claimed_user_id else None
    masked = None
    if user:
        local, domain = user.email.split("@", 1)
        masked = local[0] + "***@" + domain
    return {
        "state": record.state,
        "claiming_identity": masked,
        "expires_at": utc(record.expires_at),
    }


@router.post("/v1/pairings/{pairing_id}/claim", response_model=PairingClaimed)
async def claim(
    pairing_id: UUID, body: Claim, request: Request, who=Depends(identity), db=Depends(session)
):
    limited(request, "claim", 10)
    result = await db.execute(
        update(Pairing)
        .where(
            Pairing.id == str(pairing_id),
            Pairing.qr_hash == digest(body.qr_secret),
            Pairing.state == "pending",
            Pairing.expires_at > time.time(),
        )
        .values(state="claimed", claimed_user_id=who[0].id)
    )
    if result.rowcount != 1:
        raise HTTPException(409, "pairing_unavailable")
    audit(db, "owner", who[0].id, "pairing_claimed")
    await db.commit()
    return {"state": "claimed"}


@router.post(
    "/v1/pairings/{pairing_id}/confirm",
    status_code=201,
    response_model=PairedVehicle,
    dependencies=[Depends(bearer_scheme)],
)
async def confirm(pairing_id: UUID, body: Confirm, request: Request, db=Depends(session)):
    record = await car_pairing(request, db, pairing_id)
    result = await db.execute(
        update(Pairing)
        .where(
            Pairing.id == record.id,
            Pairing.state == "claimed",
            Pairing.expires_at > time.time(),
        )
        .values(state="consumed", consumed_at=time.time())
    )
    if result.rowcount != 1:
        raise HTTPException(409, "pairing_unavailable")
    vehicle = Vehicle(owner_id=record.claimed_user_id, display_name=body.display_name)
    db.add(vehicle)
    await db.flush()
    credential = token()
    db.add(VehicleCredential(vehicle_id=vehicle.id, credential_hash=digest(credential)))
    audit(db, "owner", record.claimed_user_id, "pairing_confirmed", vehicle.id)
    await db.commit()
    request.app.state.pairing_outcomes.inc()
    return {"vehicle_id": vehicle.id, "device_credential": credential}


@router.post(
    "/v1/pairings/{pairing_id}/cancel",
    response_model=PairingCancelled,
    dependencies=[Depends(bearer_scheme)],
)
async def cancel(pairing_id: UUID, request: Request, db=Depends(session)):
    record = await car_pairing(request, db, pairing_id)
    result = await db.execute(
        update(Pairing)
        .where(
            Pairing.id == record.id,
            Pairing.state.in_(["pending", "claimed"]),
        )
        .values(state="cancelled")
    )
    if result.rowcount != 1:
        raise HTTPException(409, "pairing_unavailable")
    await db.commit()
    return {"state": "cancelled"}


def profile_view(record: Vehicle) -> VehicleProfile:
    return VehicleProfile(
        display_name=record.display_name,
        color=record.color,
        paint_id=record.paint_id,
        model_id=record.model_id,
        model_year=record.model_year,
        model=MODELS_BY_ID.get(record.model_id or ""),
    )


@router.get("/v1/vehicle-models", response_model=list[VehicleModel])
async def vehicle_models():
    return list(VEHICLE_MODELS)


@router.get("/v1/vehicles", response_model=list[VehicleSummary])
async def vehicles(request: Request, who=Depends(identity), db=Depends(session)):
    rows = (
        await db.scalars(
            select(Vehicle).where(Vehicle.owner_id == who[0].id, Vehicle.revoked_at.is_(None))
        )
    ).all()
    return [
        {"id": v.id, **profile_view(v).model_dump(), **await snapshot(request.app, db, v.id)}
        for v in rows
    ]


@router.get("/v1/vehicles/{vehicle_id}", response_model=VehicleDetail)
async def vehicle(vehicle_id: UUID, request: Request, who=Depends(identity), db=Depends(session)):
    record = await owned(db, str(vehicle_id), who[0].id)
    car = request.app.state.registry.cars.get(record.id)
    return {
        "id": record.id,
        **profile_view(record).model_dump(),
        "last_seen_at": utc(record.last_seen_at),
        "protocol_version": 1,
        "extended_sharing_enabled": record.extended_sharing_enabled,
        "gps_history_enabled": record.gps_history_since is not None,
        "capabilities": car.capabilities.model_dump() if car else None,
        **await snapshot(request.app, db, record.id),
    }


@router.patch("/v1/vehicles/{vehicle_id}", response_model=VehicleProfile)
async def update_vehicle_profile(
    vehicle_id: UUID,
    body: VehicleProfileUpdate,
    request: Request,
    who=Depends(identity),
    db=Depends(session),
):
    vid, owner_id = str(vehicle_id), who[0].id
    await owned(db, vid, owner_id)
    lock = request.app.state.registry.locks.setdefault(vid, asyncio.Lock())
    async with lock:
        await db.rollback()
        record = await owned(db, vid, owner_id)
        for field, value in vehicle_profile_changes(record, body).items():
            setattr(record, field, value)
        if db.is_modified(record):
            audit(db, "owner", owner_id, "vehicle_profile_updated", vid)
            await db.commit()
        return profile_view(record)


def vehicle_profile_changes(record: Vehicle, body: VehicleProfileUpdate) -> dict:
    changes = body.model_dump(exclude_unset=True)
    model_id = changes.get("model_id", record.model_id)
    if paint_id := changes.get("paint_id"):
        model = MODELS_BY_ID.get(model_id or "")
        paint = model.paint(paint_id) if model else None
        if paint is None:
            raise HTTPException(422, "unknown_vehicle_paint")
        if changes.get("color", paint.hex) != paint.hex:
            raise HTTPException(422, "vehicle_paint_color_mismatch")
        changes["color"] = paint.hex
    elif "color" in changes or model_id != record.model_id:
        changes["paint_id"] = None
    return changes


@router.get("/v1/vehicles/{vehicle_id}/state", response_model=Snapshot)
async def state(vehicle_id: UUID, request: Request, who=Depends(identity), db=Depends(session)):
    await owned(db, str(vehicle_id), who[0].id)
    return await snapshot(request.app, db, str(vehicle_id), include_head_unit_telemetry=True)


def gps_history_bounds(start: AwareDatetime | None, end: AwareDatetime | None) -> tuple[float, float]:
    if start is None and end is None:
        now = time.time()
        return now - 86400, now
    if start is None or end is None:
        raise HTTPException(422, "invalid_gps_history_range")
    lower, upper = start.timestamp(), end.timestamp()
    if not 0 < upper - lower <= GPS_QUERY_MAX_SECONDS:
        raise HTTPException(422, "invalid_gps_history_range")
    return lower, upper


@router.get("/v1/vehicles/{vehicle_id}/gps-history", response_model=GpsHistory)
async def gps_history(
    vehicle_id: UUID,
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    who=Depends(identity),
    db=Depends(session),
):
    vehicle = await owned(db, str(vehicle_id), who[0].id)
    bounds = gps_history_bounds(start, end)
    enabled = vehicle.gps_history_since is not None
    points = [point async for point in gps_positions(db, vehicle.id, bounds)] if enabled else []
    return {"enabled": enabled, "points": points}


@router.put("/v1/vehicles/{vehicle_id}/gps-history", response_model=GpsHistorySetting)
async def update_gps_history(
    vehicle_id: UUID,
    body: GpsHistorySetting,
    request: Request,
    who=Depends(identity),
    db=Depends(session),
):
    vid, owner_id = str(vehicle_id), who[0].id
    await owned(db, vid, owner_id)
    async with request.app.state.registry.locks.setdefault(vid, asyncio.Lock()):
        await db.rollback()
        vehicle = await owned(db, vid, owner_id)
        if body.enabled and vehicle.gps_history_since is None:
            latest = await db.get(VehicleState, vid)
            if not latest or "gps_position" not in latest.snapshot:
                raise HTTPException(409, "gps_sharing_required")
            vehicle.gps_history_since = time.time()
            audit(db, "owner", owner_id, "gps_history_enabled", vid)
        elif not body.enabled and vehicle.gps_history_since is not None:
            await disable_gps_history(db, vehicle)
            audit(db, "owner", owner_id, "gps_history_disabled", vid)
        await db.commit()
    return body


@router.get("/v1/vehicles/{vehicle_id}/gps-hotspots", response_model=list[GpsHotspot])
async def vehicle_gps_hotspots(
    vehicle_id: UUID,
    request: Request,
    days: int = Query(7, ge=1, le=30),
    who=Depends(identity),
    db=Depends(session),
):
    vehicle = await owned(db, str(vehicle_id), who[0].id)
    if vehicle.gps_history_since is None:
        return []
    request.app.state.limiter.check("gps-hotspots:" + vehicle.id, 12)
    end = time.time()
    return await gps_hotspots(db, vehicle.id, (end - days * 86400, end))


@router.delete("/v1/vehicles/{vehicle_id}", status_code=204)
async def unpair(vehicle_id: UUID, request: Request, who=Depends(identity), db=Depends(session)):
    vid, owner_id = str(vehicle_id), who[0].id
    await owned(db, vid, owner_id)
    registry = request.app.state.registry
    async with registry.locks.setdefault(vid, asyncio.Lock()):
        await db.rollback()
        record = await owned(db, vid, owner_id)
        record.revoked_at = time.time()
        await db.execute(
            update(VehicleCredential)
            .where(VehicleCredential.vehicle_id == vid)
            .values(revoked_at=time.time())
        )
        await db.execute(delete(VehicleState).where(VehicleState.vehicle_id == vid))
        await disable_gps_history(db, record)
        await db.execute(
            update(Command)
            .where(Command.vehicle_id == vid, Command.status.in_(["accepted", "delivered"]))
            .values(status="failed")
        )
        audit(db, "owner", owner_id, "vehicle_revoked", vid)
        await db.commit()
        await registry.disconnect(vid)
        await registry.publish(vid, owner_id, "vehicle.connection", {"online": False, "stale": True})
    return Response(status_code=204)


@router.put("/v1/vehicles/{vehicle_id}/sharing", response_model=Sharing)
async def sharing(
    vehicle_id: UUID, body: Sharing, request: Request, who=Depends(identity), db=Depends(session)
):
    vid, owner_id = str(vehicle_id), who[0].id
    await owned(db, vid, owner_id)
    lock = request.app.state.registry.locks.setdefault(vid, asyncio.Lock())
    async with lock:
        await db.rollback()
        record = await owned(db, vid, owner_id)
        record.extended_sharing_enabled = body.extended_sharing_enabled
        state = await db.get(VehicleState, vid)
        if state and not body.extended_sharing_enabled:
            state.snapshot = shared_state(State.model_validate(state.snapshot), False)
        audit(
            db,
            "owner",
            owner_id,
            "sharing_enabled" if body.extended_sharing_enabled else "sharing_disabled",
            vid,
        )
        await db.commit()
        await request.app.state.registry.publish(
            vid,
            owner_id,
            "vehicle.state",
            await snapshot(request.app, db, vid, include_head_unit_telemetry=True),
        )
    return body


@router.post(
    "/v1/device/rotate", response_model=DeviceCredential, dependencies=[Depends(bearer_scheme)]
)
async def rotate(request: Request, db=Depends(session)):
    limited(request, "rotate", 10)
    car, credential = await device(db, bearer(request.headers))
    fresh = token()
    result = await db.execute(
        update(VehicleCredential)
        .where(VehicleCredential.id == credential.id, VehicleCredential.revoked_at.is_(None))
        .values(revoked_at=time.time())
    )
    if result.rowcount != 1:
        raise HTTPException(401, "credential_revoked")
    db.add(VehicleCredential(vehicle_id=car.id, credential_hash=digest(fresh)))
    audit(db, "vehicle", car.id, "credential_rotated", car.id)
    await db.commit()
    await request.app.state.registry.disconnect(car.id)
    return {"device_credential": fresh}


@router.post("/v1/vehicles/{vehicle_id}/commands", status_code=202, response_model=CommandResponse)
async def submit_command(
    vehicle_id: UUID,
    body: CommandRequest,
    request: Request,
    idempotency_key: UUID = Header(),
    who=Depends(identity),
    db=Depends(session),
):
    vid = str(vehicle_id)
    owner_id = who[0].id
    await owned(db, vid, owner_id)
    registry = request.app.state.registry
    lock = registry.locks.setdefault(vid, asyncio.Lock())
    async with lock:
        # Refresh the transaction after waiting for the per-vehicle serialization lock.
        await db.rollback()
        await owned(db, vid, owner_id)
        params = body.parameters.model_dump()
        existing = await db.scalar(
            select(Command).where(
                Command.vehicle_id == vid, Command.idempotency_key == str(idempotency_key)
            )
        )
        if existing:
            if existing.action != body.action or command_view(existing)["parameters"] != params:
                raise HTTPException(409, "idempotency_conflict")
            if existing.status in ("accepted", "delivered") and existing.expires_at <= time.time():
                existing.status = "expired"
                await db.commit()
            return command_view(existing)
        request.app.state.limiter.check(
            "command:" + vid, request.app.state.settings.commands_per_minute
        )
        car = registry.cars.get(vid)
        current = await snapshot(request.app, db, vid)
        state_data = current["state"] or {}
        if (
            not current["online"]
            or current["stale"]
            or state_data.get("gear") != "P"
            or state_data.get("speed_kmh") is None
            or state_data["speed_kmh"] >= 1
            or state_data.get("source") not in ("byd_auto", "di_plus")
            or any(
                state_data.get("quality", {}).get(field) != "measured"
                for field in ("gear", "speed_kmh")
            )
        ):
            raise HTTPException(409, "offline_stale_or_unsafe")
        if not car.capabilities.remote_enabled or body.action not in car.capabilities.actions:
            raise HTTPException(409, "unsupported_or_disabled")
        if body.action == "climate.temperature" and not car.capabilities.supports_temperature(
            params["celsius"]
        ):
            raise HTTPException(422, "temperature_out_of_range_or_step")
        pending = await db.scalar(
            select(Command.id).where(
                Command.vehicle_id == vid,
                Command.status.in_(["accepted", "delivered"]),
                Command.expires_at > time.time(),
            )
        )
        if pending:
            raise HTTPException(409, "command_in_progress")
        command = Command(
            vehicle_id=vid,
            user_id=owner_id,
            action=body.action,
            parameters=params,
            idempotency_key=str(idempotency_key),
            expires_at=time.time() + request.app.state.settings.command_ttl_seconds,
        )
        db.add(command)
        audit(db, "owner", owner_id, "command_created", vid)
        try:
            await db.commit()
        except IntegrityError:
            await db.rollback()
            raise HTTPException(409, "idempotency_conflict") from None
        try:
            if registry.cars.get(vid) is not car or not registry.online(vid):
                raise RuntimeError("connection_replaced")
            await car.send(
                "command.execute",
                {
                    "command_id": command.id,
                    "action": command.action,
                    "parameters": params,
                    "expires_at": utc(command.expires_at),
                },
            )
            await db.execute(
                update(Command)
                .where(Command.id == command.id, Command.status == "accepted")
                .values(status="delivered")
            )
            await db.commit()
            await db.refresh(command)
        except (TimeoutError, RuntimeError, OSError):
            command.status = "failed"
            await db.commit()
        return command_view(command)


@router.get("/v1/vehicles/{vehicle_id}/commands/{command_id}", response_model=CommandResponse)
async def command_status(
    vehicle_id: UUID, command_id: UUID, who=Depends(identity), db=Depends(session)
):
    await owned(db, str(vehicle_id), who[0].id)
    command = await db.get(Command, str(command_id))
    if not command or command.vehicle_id != str(vehicle_id):
        raise HTTPException(404, "command_not_found")
    if command.status in ("accepted", "delivered") and command.expires_at <= time.time():
        command.status = "expired"
        await db.commit()
    return command_view(command)
