"""Run inside a disposable API container; creates an owner in its test database."""

import asyncio
import json
import re
import secrets
import time
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4

from websockets.sync.client import connect

from dicar_server.config import Settings
from dicar_server.db.models import User
from dicar_server.db.session import database
from dicar_server.healthcheck import main as healthcheck
from dicar_server.models.protocol import utc
from dicar_server.security.auth import passwords

HTTP = "http://127.0.0.1:8000"
WS = "ws://127.0.0.1:8000/v1/ws/"


def download(path):
    with build_opener(ProxyHandler({})).open(HTTP + path, timeout=10) as response:
        assert response.status == 200, path
        return response.read()


def web_assets():
    index = download("/").decode()
    assert 'name="viewport"' in index
    assets = set(re.findall(r'(?:src|href)="(/app-assets/[^"#]+)', index))
    assets.update(("/app-assets/api.js", "/app-assets/model.js", "/sw.js"))
    manifest = request("GET", "/manifest.webmanifest")
    assert manifest["start_url"] == "/" and manifest["scope"] == "/"
    for icon in manifest["icons"]:
        assert download(icon["src"]).startswith(b"\x89PNG\r\n\x1a\n")
    for asset in assets:
        assert download(asset), asset


def request(method, path, body=None, headers=None, status=200):
    data = json.dumps(body).encode() if body is not None else None
    call = Request(
        HTTP + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", **(headers or {})},
    )
    try:
        response = build_opener(ProxyHandler({})).open(call, timeout=10)
    except HTTPError as error:
        response = error
    with response:
        assert response.status == status, (method, path, response.status)
        raw = response.read()
        return json.loads(raw) if raw else None


def authorization(value):
    return {"Authorization": "Bearer " + value}


def send(socket, kind, payload):
    socket.send(
        json.dumps(
            {
                "version": 1,
                "type": kind,
                "message_id": str(uuid4()),
                "timestamp": utc(time.time()),
                "payload": payload,
            }
        )
    )


def receive(socket, kind):
    data = json.loads(socket.recv(timeout=10))
    assert data["version"] == 1 and data["type"] == kind
    return data["payload"]


async def seed_owner(email, password):
    engine, sessions = database(Settings().database_url)
    try:
        async with sessions() as db:
            db.add(User(email=email, password_hash=passwords.hash(password)))
            await db.commit()
    finally:
        await engine.dispose()


def relay(owner, paired):
    vid = paired["vehicle_id"]
    endpoint = f"/v1/vehicles/{vid}/commands"
    with connect(WS + "car", additional_headers=authorization(paired["device_credential"])) as car:
        with connect(WS + "mobile", additional_headers=owner) as phone:
            send(phone, "vehicle.subscribe", {"vehicle_id": vid})
            assert receive(phone, "vehicle.state")["stale"]
            send(car, "vehicle.capabilities", {"actions": ["climate.power"], "remote_enabled": True})
            send(
                car,
                "vehicle.state",
                {
                    "observed_at": utc(time.time()),
                    "source": "byd_auto",
                    "quality": {"speed_kmh": "measured", "gear": "measured"},
                    "gear": "P",
                    "speed_kmh": 0.0,
                    "soc_percent": 68.0,
                    "charging_status": "charging",
                },
            )
            current = receive(phone, "vehicle.state")
            assert current["online"] and not current["stale"]
            assert current["state"]["soc_percent"] == 68.0
            headers = {**owner, "Idempotency-Key": str(uuid4())}
            body = {"action": "climate.power", "parameters": {"enabled": True}}
            command = request("POST", endpoint, body, headers, status=202)
            cid = command["command_id"]
            assert receive(car, "command.execute")["command_id"] == cid
            assert request("POST", endpoint, body, headers, status=202)["command_id"] == cid
            send(car, "command.result", {"command_id": cid, "status": "sent_unconfirmed"})
            assert receive(phone, "command.result")["status"] == "sent_unconfirmed"
            assert request("GET", endpoint + "/" + cid, headers=owner)["status"] == "sent_unconfirmed"


def main():
    healthcheck()
    web_assets()
    assert request("GET", "/healthz") == {"status": "ok"}
    assert request("GET", "/.well-known/dicar")["registration_mode"] == "disabled"
    email, password = f"smoke-{uuid4()}@example.invalid", secrets.token_urlsafe(24)
    asyncio.run(seed_owner(email, password))
    tokens = request("POST", "/v1/auth/login", {"email": email, "password": password})
    owner = authorization(tokens["access_token"])
    pairing = request("POST", "/v1/pairings", status=201)
    path = "/v1/pairings/" + pairing["pairing_id"]
    request("POST", path + "/claim", {"qr_secret": pairing["qr_secret"]}, owner)
    car = authorization(pairing["car_secret"])
    assert request("GET", path, headers=car)["state"] == "claimed"
    paired = request("POST", path + "/confirm", {"display_name": "Smoke test"}, car, status=201)
    relay(owner, paired)
    request("DELETE", "/v1/vehicles/" + paired["vehicle_id"], headers=owner, status=204)
    assert request("GET", "/v1/vehicles", headers=owner) == []
    fresh = request("POST", "/v1/auth/refresh", {"refresh_token": tokens["refresh_token"]})
    request("POST", "/v1/auth/refresh", {"refresh_token": tokens["refresh_token"]}, status=401)
    owner = authorization(fresh["access_token"])
    request("POST", "/v1/auth/logout", headers=owner, status=204)
    request("GET", "/v1/me", headers=owner, status=401)
    print("Container smoke passed: PWA assets, readiness, pairing, telemetry, commands, revocation, refresh.")


if __name__ == "__main__":
    main()
