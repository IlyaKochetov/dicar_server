from uuid import uuid4

import pytest
from conftest import authorization, login, message, pair
from starlette.websockets import WebSocketDisconnect


def test_owner_isolation(client):
    owner = authorization(login(client)["access_token"])
    other = authorization(login(client, "other@example.org")["access_token"])
    vid = pair(client, owner)["vehicle_id"]
    assert client.get("/v1/vehicles", headers=other).json() == []
    for suffix in ("", "/state", "/commands/" + str(uuid4())):
        assert client.get(f"/v1/vehicles/{vid}" + suffix, headers=other).status_code == 404
    assert client.delete(f"/v1/vehicles/{vid}", headers=other).status_code == 404
    assert (
        client.post(
            f"/v1/vehicles/{vid}/commands",
            headers={**other, "Idempotency-Key": str(uuid4())},
            json={"action": "climate.power", "parameters": {"enabled": True}},
        ).status_code
        == 404
    )
    with client.websocket_connect("/v1/ws/mobile", headers=other) as phone:
        phone.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
        with pytest.raises(WebSocketDisconnect):
            phone.receive_json()


def test_pairing_requires_car_and_single_claim(client):
    headers = authorization(login(client)["access_token"])
    data = client.post("/v1/pairings").json()
    path = "/v1/pairings/" + data["pairing_id"]
    assert client.post(path + "/confirm", headers=headers, json={}).status_code == 401
    assert client.get(path, headers=headers).status_code == 401
    for expected in (200, 409):
        assert (
            client.post(
                path + "/claim", headers=headers, json={"qr_secret": data["qr_secret"]}
            ).status_code
            == expected
        )
    car = authorization(data["car_secret"])
    assert client.post(path + "/confirm", headers=car, json={}).status_code == 201
    assert client.post(path + "/confirm", headers=car, json={}).status_code == 409


def test_refresh_logout_and_revocation(client):
    tokens = login(client)
    fresh = client.post("/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).json()
    assert (
        client.post("/v1/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code
        == 401
    )
    headers = authorization(fresh["access_token"])
    paired = pair(client, headers)
    assert client.delete("/v1/vehicles/" + paired["vehicle_id"], headers=headers).status_code == 204
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/v1/ws/car", headers=authorization(paired["device_credential"])
        ):
            pass
    assert client.post("/v1/auth/logout", headers=headers).status_code == 204
    assert client.get("/v1/me", headers=headers).status_code == 401
    assert (
        client.post("/v1/auth/refresh", json={"refresh_token": fresh["refresh_token"]}).status_code
        == 401
    )


def test_no_public_operator_or_docs(client):
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/readyz").status_code == 401
    assert client.get("/metrics").status_code == 401
    assert client.post("/v1/auth/register").status_code == 403


def test_unpaired_and_owner_cannot_authenticate_as_car(client):
    for value in ("invalid", login(client)["access_token"]):
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/v1/ws/car", headers=authorization(value)):
                pass


def test_expired_and_cancelled_pairing(client, app):
    import time

    from sqlalchemy import update

    from dicar_server.db.models import Pairing

    headers = authorization(login(client)["access_token"])
    data = client.post("/v1/pairings").json()
    path = "/v1/pairings/" + data["pairing_id"]

    async def expire():
        async with app.state.sessions() as db:
            await db.execute(
                update(Pairing)
                .where(Pairing.id == data["pairing_id"])
                .values(expires_at=time.time() - 1)
            )
            await db.commit()

    client.portal.call(expire)
    assert (
        client.post(
            path + "/claim", headers=headers, json={"qr_secret": data["qr_secret"]}
        ).status_code
        == 409
    )
    assert client.get(path, headers=authorization(data["car_secret"])).status_code == 409
    data = client.post("/v1/pairings").json()
    path = "/v1/pairings/" + data["pairing_id"]
    assert (
        client.post(path + "/cancel", headers=authorization(data["car_secret"])).status_code == 200
    )
    assert (
        client.post(
            path + "/claim", headers=headers, json={"qr_secret": data["qr_secret"]}
        ).status_code
        == 409
    )


def test_rotated_device_credential_cannot_be_reused(client):
    paired = pair(client, authorization(login(client)["access_token"]))
    previous = authorization(paired["device_credential"])
    fresh = client.post("/v1/device/rotate", headers=previous)
    assert fresh.status_code == 200
    assert client.post("/v1/device/rotate", headers=previous).status_code == 401
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/v1/ws/car", headers=previous):
            pass
    with client.websocket_connect(
        "/v1/ws/car", headers=authorization(fresh.json()["device_credential"])
    ):
        pass
