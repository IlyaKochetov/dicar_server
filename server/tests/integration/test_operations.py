import time

import pytest
from conftest import authorization, login, message, pair
from sqlalchemy import text
from starlette.websockets import WebSocketDisconnect

from dicar_server.models.protocol import utc


def test_readiness_checks_complete_schema(client, app):
    headers = authorization(app.state.settings.secret_key)
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz", headers=headers).status_code == 200

    async def remove_table():
        async with app.state.engine.begin() as db:
            await db.execute(text("DROP TABLE audit_events"))

    client.portal.call(remove_table)
    response = client.get("/readyz", headers=headers)
    assert response.status_code == 503
    assert response.json() == {"error": {"code": "database_unavailable"}}
    assert client.get("/healthz").status_code == 200


def test_readiness_rejects_pending_catalog_migration(client, app):
    async def remove_column():
        async with app.state.engine.begin() as db:
            await db.execute(text("ALTER TABLE vehicles DROP COLUMN extended_sharing_enabled"))

    client.portal.call(remove_column)
    response = client.get("/readyz", headers=authorization(app.state.settings.secret_key))
    assert response.status_code == 503


def test_http_limits_and_redacted_validation(client):
    secret = "private-password-must-not-appear"
    response = client.post("/v1/auth/login", json={"email": "x", "password": secret})
    assert response.status_code == 422
    assert secret not in response.text
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Request-ID"]
    response = client.post("/v1/auth/login", content=b"x" * 32769)
    assert response.status_code == 413
    assert response.json() == {"error": {"code": "body_too_large"}}


@pytest.mark.parametrize("payload", [b"binary", "{", "[" * 10 + "0" + "]" * 10])
def test_invalid_websocket_frames_close_cleanly(client, payload):
    headers = authorization(login(client)["access_token"])
    with client.websocket_connect("/v1/ws/mobile", headers=headers) as phone:
        if isinstance(payload, bytes):
            phone.send_bytes(payload)
        else:
            phone.send_text(payload)
        with pytest.raises(WebSocketDisconnect) as error:
            phone.receive_json()
        assert error.value.code == 1008


def test_replacement_car_requires_new_state(client):
    headers = authorization(login(client)["access_token"])
    paired = pair(client, headers)
    device = authorization(paired["device_credential"])
    vid = paired["vehicle_id"]
    with client.websocket_connect("/v1/ws/mobile", headers=headers) as phone:
        phone.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
        phone.receive_json()
        with client.websocket_connect("/v1/ws/car", headers=device) as old:
            assert phone.receive_json()["payload"]["online"]
            old.send_json(message("vehicle.state", {"observed_at": utc(time.time())}))
            assert not phone.receive_json()["payload"]["stale"]
            with client.websocket_connect("/v1/ws/car", headers=device):
                assert phone.receive_json()["payload"]["stale"]
                with pytest.raises(WebSocketDisconnect):
                    old.receive_json()
                state = client.get(f"/v1/vehicles/{vid}/state", headers=headers).json()
                assert state["connection"] == "online_with_stale_state"


def test_restart_fails_pending_command_without_replay(app):
    from fastapi.testclient import TestClient

    from dicar_server.db.models import Command
    from dicar_server.main import create_app

    with TestClient(app) as initial:
        headers = authorization(login(initial)["access_token"])
        vid = pair(initial, headers)["vehicle_id"]
        user_id = initial.get("/v1/me", headers=headers).json()["id"]

        async def seed_pending():
            from uuid import uuid4

            async with app.state.sessions() as db:
                command = Command(
                    vehicle_id=vid,
                    user_id=user_id,
                    action="climate.power",
                    parameters={"enabled": True},
                    idempotency_key=str(uuid4()),
                    expires_at=time.time() + 10,
                )
                db.add(command)
                await db.commit()
                return command.id

        cid = initial.portal.call(seed_pending)
    with TestClient(create_app(app.state.settings)) as restarted:
        response = restarted.get(f"/v1/vehicles/{vid}/commands/{cid}", headers=headers)
        assert response.status_code == 200
        assert response.json()["status"] == "failed"
        state = restarted.get(f"/v1/vehicles/{vid}/state", headers=headers).json()
        assert state["connection"] == "offline"
