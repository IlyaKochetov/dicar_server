import asyncio
import time
from dataclasses import dataclass, field

from fastapi import HTTPException, WebSocket
from sqlalchemy.exc import SQLAlchemyError

from dicar_server.db.models import Vehicle, identifier
from dicar_server.models.protocol import Capabilities, utc
from dicar_server.security.auth import owner


def envelope(kind: str, payload: dict) -> dict:
    return {
        "version": 1,
        "type": kind,
        "message_id": identifier(),
        "timestamp": utc(time.time()),
        "payload": payload,
    }


@dataclass
class Connection:
    socket: WebSocket
    connected_at: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    capabilities: Capabilities = field(default_factory=Capabilities)
    session_id: str | None = None
    access_token: str = field(default="", repr=False)
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def send(self, kind: str, payload: dict):
        async with asyncio.timeout(5):
            async with self.send_lock:
                await self.socket.send_json(envelope(kind, payload))


class Registry:
    def __init__(self, sessions, settings):
        self.sessions = sessions
        self.settings = settings
        self.cars: dict[str, Connection] = {}
        self.mobiles: dict[WebSocket, tuple[str, set[str], Connection]] = {}
        self.locks: dict[str, asyncio.Lock] = {}

    def online(self, vehicle_id: str) -> bool:
        car = self.cars.get(vehicle_id)
        return bool(car and time.time() - car.last_seen < 60)

    async def disconnect(self, vehicle_id: str):
        car = self.cars.pop(vehicle_id, None)
        if car:
            await car.socket.close(code=4001)

    async def publish(self, vehicle_id: str, owner_id: str, kind: str, payload: dict):
        for socket, (user_id, subscriptions, connection) in list(self.mobiles.items()):
            if user_id == owner_id and vehicle_id in subscriptions:
                try:
                    async with self.sessions() as db:
                        user, _ = await owner(db, self.settings, connection.access_token)
                        vehicle = await db.get(Vehicle, vehicle_id)
                        if not vehicle or vehicle.owner_id != user.id:
                            raise HTTPException(403, "subscription_revoked")
                        if vehicle.revoked_at and kind != "vehicle.connection":
                            raise HTTPException(403, "subscription_revoked")
                    await connection.send(kind, {"vehicle_id": vehicle_id, **payload})
                except (HTTPException, SQLAlchemyError, TimeoutError, RuntimeError, OSError):
                    self.mobiles.pop(socket, None)
                    try:
                        await socket.close(code=4008)
                    except RuntimeError:
                        pass
