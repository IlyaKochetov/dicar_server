import asyncio
import json
import time
from collections import deque

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from dicar_server.api.routes import audit, owned
from dicar_server.db.models import Command, VehicleState
from dicar_server.models.protocol import Capabilities, Envelope, Result, State, Subscription
from dicar_server.security.auth import bearer, device, owner
from dicar_server.services.gps_history import archive_gps_fix
from dicar_server.services.state import shared_state, snapshot
from dicar_server.ws.registry import Connection

router = APIRouter()


def depth(value, level=0):
    if level > 8:
        raise ValueError("message nesting exceeds limit")
    if isinstance(value, dict):
        for item in value.values():
            depth(item, level + 1)
    elif isinstance(value, list):
        for item in value:
            depth(item, level + 1)


async def receive(socket, seen, last_timestamp):
    async with asyncio.timeout(20):
        frame = await socket.receive()
    if frame["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(frame.get("code", 1000))
    raw = frame.get("text")
    if not isinstance(raw, str):
        raise ValueError("only text frames are supported")
    if len(raw.encode()) > 32768:
        raise ValueError("message too large")
    data = json.loads(raw)
    depth(data)
    message = Envelope.model_validate(data)
    stamp = message.timestamp.timestamp()
    if abs(time.time() - stamp) > 60 or stamp < last_timestamp:
        raise ValueError("invalid message timestamp or sequence")
    if str(message.message_id) in seen:
        return None, last_timestamp
    seen.append(str(message.message_id))
    return message, stamp


@router.websocket("/v1/ws/{role}")
async def websocket(socket: WebSocket, role: str):
    app = socket.app
    registry = app.state.registry
    vehicle = None
    connection = Connection(socket)
    credential = ""
    try:
        if role not in ("car", "mobile") or socket.query_params:
            raise HTTPException(401, "invalid_handshake")
        app.state.limiter.check("ws:global", 1000)
        app.state.limiter.check("ws:" + (socket.client.host if socket.client else "unknown"), 30)
        credential = bearer(socket.headers)
        async with app.state.sessions() as db:
            if role == "car":
                vehicle, record = await device(db, credential)
                record.last_used_at = time.time()
                await db.commit()
            else:
                user, session = await owner(db, app.state.settings, credential)
                if sum(1 for uid, _, _ in registry.mobiles.values() if uid == user.id) >= 4:
                    raise HTTPException(429, "connection_limit")
                connection.session_id = session.id
                connection.access_token = credential
        await socket.accept()
        if role == "car":
            assert vehicle is not None
            old = registry.cars.get(vehicle.id)
            registry.cars[vehicle.id] = connection
            if old:
                await old.socket.close(code=4001)
            await registry.publish(
                vehicle.id, vehicle.owner_id, "vehicle.connection", {"online": True, "stale": True}
            )
        else:
            registry.mobiles[socket] = (user.id, set(), connection)
        seen: deque[str] = deque(maxlen=1024)
        last_timestamp = 0.0
        while True:
            try:
                message, last_timestamp = await receive(socket, seen, last_timestamp)
            except TimeoutError:
                async with app.state.sessions() as db:
                    if role == "car":
                        await device(db, credential)
                    else:
                        await owner(db, app.state.settings, credential)
                if time.time() - connection.last_seen >= 60:
                    break
                await connection.send("heartbeat", {})
                continue
            app.state.limiter.check("ws-message:" + str(id(socket)), 300)
            connection.last_seen = time.time()
            if not message:
                continue
            async with app.state.sessions() as db:
                if role == "mobile":
                    user, _ = await owner(db, app.state.settings, credential)
                    if message.type == "heartbeat":
                        if message.payload:
                            raise ValueError("heartbeat payload must be empty")
                        continue
                    if message.type != "vehicle.subscribe":
                        raise ValueError("mobile message type forbidden")
                    sub = Subscription.model_validate(message.payload)
                    vid = str(sub.vehicle_id)
                    owner_id = user.id
                    await owned(db, vid, owner_id)
                    async with registry.locks.setdefault(vid, asyncio.Lock()):
                        await db.rollback()
                        await owned(db, vid, owner_id)
                        subscriptions = registry.mobiles[socket][1]
                        if len(subscriptions) >= 100 and vid not in subscriptions:
                            raise ValueError("subscription limit")
                        subscriptions.add(vid)
                        await connection.send(
                            "vehicle.state",
                            await snapshot(app, db, vid, include_head_unit_telemetry=True),
                        )
                    continue
                vehicle, _ = await device(db, credential)
                if registry.cars.get(vehicle.id) is not connection:
                    break
                now = time.time()
                vehicle.last_seen_at = now
                if message.type == "heartbeat":
                    if message.payload:
                        raise ValueError("heartbeat payload must be empty")
                elif message.type == "vehicle.capabilities":
                    connection.capabilities = Capabilities.model_validate(message.payload)
                elif message.type == "vehicle.state":
                    state = State.model_validate(message.payload)
                    observed = state.observed_at.timestamp()
                    observations = (state, state.gps_position, state.hardware_info)
                    if any(
                        item is not None and item.observed_at.timestamp() > now + 5
                        for item in observations
                    ):
                        raise ValueError("future observation")
                    lock = registry.locks.setdefault(vehicle.id, asyncio.Lock())
                    async with lock:
                        # Serialize consent changes and uploads; re-read consent after waiting.
                        await db.refresh(vehicle)
                        if vehicle.revoked_at:
                            raise ValueError("vehicle revoked")
                        if registry.cars.get(vehicle.id) is not connection:
                            break
                        record = await db.get(VehicleState, vehicle.id)
                        if record and observed < record.observed_at:
                            raise ValueError("out of order observation")
                        values = dict(
                            snapshot=shared_state(state, vehicle.extended_sharing_enabled),
                            observed_at=observed,
                            received_at=now,
                        )
                        if record:
                            for key, value in values.items():
                                setattr(record, key, value)
                        else:
                            db.add(VehicleState(vehicle_id=vehicle.id, **values))
                        await archive_gps_fix(db, vehicle, state)
                        await db.commit()
                        await registry.publish(
                            vehicle.id,
                            vehicle.owner_id,
                            "vehicle.state",
                            await snapshot(app, db, vehicle.id, include_head_unit_telemetry=True),
                        )
                    continue
                elif message.type == "command.result":
                    result = Result.model_validate(message.payload)
                    command = await db.get(Command, str(result.command_id))
                    if not command or command.vehicle_id != vehicle.id:
                        raise ValueError("command not assigned to vehicle")
                    if command.status in ("accepted", "delivered"):
                        command.status = result.status if command.expires_at > now else "expired"
                        command.detail_code = result.detail_code
                        audit(db, "vehicle", vehicle.id, "command_result", vehicle.id)
                        app.state.command_outcomes.labels(status=command.status).inc()
                        await db.commit()
                        await registry.publish(
                            vehicle.id,
                            vehicle.owner_id,
                            "command.result",
                            {
                                "command_id": command.id,
                                "status": command.status,
                                "detail_code": command.detail_code,
                            },
                        )
                else:
                    raise ValueError("car message type forbidden")
                await db.commit()
    except (
        HTTPException,
        ValidationError,
        ValueError,
        RecursionError,
        WebSocketDisconnect,
        RuntimeError,
        OSError,
        SQLAlchemyError,
    ):
        try:
            await socket.close(code=1008)
        except RuntimeError:
            pass
    finally:
        registry.mobiles.pop(socket, None)
        if vehicle and registry.cars.get(vehicle.id) is connection:
            registry.cars.pop(vehicle.id, None)
            await registry.publish(
                vehicle.id, vehicle.owner_id, "vehicle.connection", {"online": False, "stale": True}
            )
