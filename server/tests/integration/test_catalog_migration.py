import asyncio
import secrets

from alembic.config import Config
from sqlalchemy import text

from alembic import command
from dicar_server.db.models import Vehicle
from dicar_server.db.session import database


def test_existing_vehicle_defaults_to_private_sharing(tmp_path, monkeypatch):
    url = f"sqlite+aiosqlite:///{tmp_path}/upgrade.db"
    monkeypatch.setenv("DICAR_PUBLIC_URL", "https://migration.test")
    monkeypatch.setenv("DICAR_SECRET_KEY", secrets.token_hex(32))
    monkeypatch.setenv("DICAR_DATABASE_URL", url)
    config = Config("alembic.ini")
    command.upgrade(config, "98f6f39acc66")

    async def seed_old_schema():
        engine, _ = database(url)
        async with engine.begin() as db:
            await db.execute(
                text(
                    "INSERT INTO users (id, email, password_hash, status, created_at) "
                    "VALUES (:id, :email, :hash, 'active', 0)"
                ),
                {"id": "owner", "email": "owner@example.org", "hash": "unused"},
            )
            await db.execute(
                text(
                    "INSERT INTO vehicles (id, owner_id, display_name, created_at) "
                    "VALUES ('car', 'owner', 'Existing vehicle', 0)"
                )
            )
        await engine.dispose()

    asyncio.run(seed_old_schema())
    command.upgrade(config, "head")
    command.check(config)

    async def verify():
        engine, sessions = database(url)
        async with sessions() as db:
            vehicle = await db.get(Vehicle, "car")
            assert vehicle.display_name == "Existing vehicle"
            assert vehicle.extended_sharing_enabled is False
            assert vehicle.gps_history_since is None
            assert vehicle.color is vehicle.model_id is vehicle.model_year is None
            assert vehicle.paint_id is None
        await engine.dispose()

    asyncio.run(verify())
