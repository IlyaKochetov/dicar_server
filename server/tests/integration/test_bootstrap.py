import json
import time
from types import SimpleNamespace

from conftest import authorization, login, pair

from dicar_server.cli import run
from dicar_server.db.models import VehicleGpsPosition
from dicar_server.models.protocol import utc


def configure(monkeypatch, app, email, password):
    monkeypatch.setenv("DICAR_PUBLIC_URL", app.state.settings.public_url)
    monkeypatch.setenv("DICAR_SECRET_KEY", app.state.settings.secret_key)
    monkeypatch.setenv("DICAR_DATABASE_URL", app.state.settings.database_url)
    monkeypatch.setattr("builtins.input", lambda _: email)
    monkeypatch.setattr("getpass.getpass", lambda _: password)


def test_bootstrapped_owner_can_login(client, app, monkeypatch):
    configure(monkeypatch, app, " New.Owner@example.org ", "bootstrap-password-123")
    client.portal.call(run, SimpleNamespace(action="create-owner"))
    response = client.post(
        "/v1/auth/login", json={"email": "new.owner@example.org", "password": "bootstrap-password-123"}
    )
    assert response.status_code == 200
    account = client.get("/v1/me", headers=authorization(response.json()["access_token"]))
    assert account.json()["email"] == "new.owner@example.org"


def test_password_recovery_revokes_existing_session(client, app, monkeypatch):
    previous = login(client)
    configure(monkeypatch, app, "owner@example.org", "replacement-password-123")
    client.portal.call(run, SimpleNamespace(action="reset-password"))
    assert client.get("/v1/me", headers=authorization(previous["access_token"])).status_code == 401
    assert (
        client.post("/v1/auth/refresh", json={"refresh_token": previous["refresh_token"]}).status_code
        == 401
    )
    response = client.post(
        "/v1/auth/login", json={"email": "owner@example.org", "password": "replacement-password-123"}
    )
    assert response.status_code == 200


def test_owner_export_includes_old_gps_fixes(client, app, monkeypatch, capsys):
    headers = authorization(login(client)["access_token"])
    archived = pair(client, headers)["vehicle_id"]
    empty = pair(client, headers)["vehicle_id"]
    observed = int(time.time()) - 31 * 86400

    async def seed_archive():
        async with app.state.sessions() as db:
            db.add_all(
                VehicleGpsPosition(
                    vehicle_id=archived, observed_at=stamp, latitude_deg=0, longitude_deg=1
                )
                for stamp in (observed, observed + 10)
            )
            await db.commit()

    client.portal.call(seed_archive)
    configure(monkeypatch, app, "owner@example.org", "unused-password-123")
    client.portal.call(run, SimpleNamespace(action="export-owner"))
    result = json.loads(capsys.readouterr().out)
    archives = {vehicle["id"]: vehicle["gps_history"] for vehicle in result["vehicles"]}
    assert [point["observed_at"] for point in archives[archived]] == [
        utc(observed), utc(observed + 10)
    ]
    assert archives[empty] == []
