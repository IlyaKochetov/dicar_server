import argparse
import asyncio
import getpass
import json
import time

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from dicar_server.config import Settings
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
from dicar_server.db.session import database
from dicar_server.security.auth import passwords
from dicar_server.services.gps_history import gps_positions


async def export_owner(db: AsyncSession, user: User) -> None:
    vehicles = await db.scalars(select(Vehicle).where(Vehicle.owner_id == user.id))
    print(f'{{"email": {json.dumps(user.email)}, "vehicles": [')
    for index, vehicle in enumerate(vehicles):
        state = await db.get(VehicleState, vehicle.id)
        metadata = {
            "id": vehicle.id,
            "display_name": vehicle.display_name,
            "state": state.snapshot if state else None,
        }
        separator = "," if index else ""
        print(separator + json.dumps(metadata).removesuffix("}") + ', "gps_history": [')
        separator = ""
        async for point in gps_positions(db, vehicle.id):
            print(separator + json.dumps(point))
            separator = ","
        print("]}")
    print("]}")


async def run(args):
    settings = Settings()
    engine, sessions = database(settings.database_url)
    try:
        email = input("Owner email: ").strip().lower()
        if "@" not in email or len(email) > 254:
            raise SystemExit("Invalid email")
        async with sessions() as db:
            user = await db.scalar(select(User).where(User.email == email))
            if args.action in ("create-owner", "reset-password"):
                if args.action == "create-owner" and user:
                    raise SystemExit("Owner already exists")
                if args.action == "reset-password" and not user:
                    raise SystemExit("Owner not found")
                password = getpass.getpass("Password (at least 12 characters): ")
                if len(password) < 12 or len(password) > 1024:
                    raise SystemExit("Password must contain 12–1024 characters")
                if password != getpass.getpass("Repeat password: "):
                    raise SystemExit("Passwords do not match")
                if not user:
                    user = User(email=email, password_hash=passwords.hash(password))
                    db.add(user)
                else:
                    user.password_hash = passwords.hash(password)
                    await db.execute(
                        update(UserSession)
                        .where(UserSession.user_id == user.id)
                        .values(revoked_at=time.time())
                    )
                await db.commit()
                print("Owner saved. Password recovery revokes all phone sessions.")
            elif not user:
                raise SystemExit("Owner not found")
            elif args.action == "export-owner":
                await export_owner(db, user)
            elif args.action == "delete-owner":
                if input("Type DELETE to permanently remove owner data: ") != "DELETE":
                    raise SystemExit("Cancelled")
                ids = select(Vehicle.id).where(Vehicle.owner_id == user.id)
                await db.execute(
                    delete(AuditEvent).where(
                        (AuditEvent.actor_id == user.id) | AuditEvent.vehicle_id.in_(ids)
                    )
                )
                for model in (Command, VehicleState, VehicleCredential):
                    await db.execute(delete(model).where(model.vehicle_id.in_(ids)))
                await db.execute(delete(Vehicle).where(Vehicle.owner_id == user.id))
                await db.execute(delete(Pairing).where(Pairing.claimed_user_id == user.id))
                await db.execute(delete(UserSession).where(UserSession.user_id == user.id))
                await db.delete(user)
                await db.commit()
                print("Owner data deleted. Existing sockets lose authorization on next check.")
    finally:
        await engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "action", choices=["create-owner", "reset-password", "export-owner", "delete-owner"]
    )
    asyncio.run(run(parser.parse_args()))
