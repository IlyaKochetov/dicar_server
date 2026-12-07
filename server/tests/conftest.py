import asyncio
import secrets

import pytest
from fastapi.testclient import TestClient

from dicar_server.config import Settings
from dicar_server.db.models import Base, User
from dicar_server.main import create_app
from dicar_server.security.auth import passwords


@pytest.fixture
def app(tmp_path):
    settings = Settings(
        public_url="https://dicar.test",
        secret_key=secrets.token_hex(32),
        database_url=f"sqlite+aiosqlite:///{tmp_path}/test.db",
    )
    application = create_app(settings)

    async def prepare():
        async with application.state.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with application.state.sessions() as db:
            db.add_all(
                [
                    User(email=email, password_hash=passwords.hash("test-password-123"))
                    for email in ("owner@example.org", "other@example.org")
                ]
            )
            await db.commit()

    asyncio.run(prepare())
    return application


@pytest.fixture
def client(app):
    with TestClient(app) as connection:
        yield connection


def login(client, email="owner@example.org"):
    response = client.post("/v1/auth/login", json={"email": email, "password": "test-password-123"})
    assert response.status_code == 200, response.text
    return response.json()


def authorization(value):
    return {"Authorization": "Bearer " + value}


def pair(client, headers):
    pairing = client.post("/v1/pairings").json()
    path = "/v1/pairings/" + pairing["pairing_id"]
    assert (
        client.post(
            path + "/claim", headers=headers, json={"qr_secret": pairing["qr_secret"]}
        ).status_code
        == 200
    )
    response = client.post(path + "/confirm", headers=authorization(pairing["car_secret"]), json={})
    assert response.status_code == 201, response.text
    return response.json()


def message(kind, payload):
    import time
    from uuid import uuid4

    from dicar_server.models.protocol import utc

    return {
        "version": 1,
        "type": kind,
        "message_id": str(uuid4()),
        "timestamp": utc(time.time()),
        "payload": payload,
    }
