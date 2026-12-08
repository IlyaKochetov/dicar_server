import time

import pytest
from conftest import authorization, login, message, pair
from sqlalchemy import select

from dicar_server.db.models import Vehicle, VehicleGpsPosition
from dicar_server.models.protocol import utc


def position(stamp):
    return {"observed_at": utc(stamp), "latitude_deg": 0.0, "longitude_deg": 1.0, "accuracy_m": 8.0}


def test_gps_history_requires_owner_opt_in_and_clears_on_head_unit_opt_out(client, app):
    owner = authorization(login(client)["access_token"])
    other = authorization(login(client, "other@example.org")["access_token"])
    paired = pair(client, owner)
    vid = paired["vehicle_id"]
    device = authorization(paired["device_credential"])
    path = f"/v1/vehicles/{vid}/gps-history"

    assert client.get(path, headers=owner).json() == {"enabled": False, "points": []}
    assert client.get(path, headers=other).status_code == 404
    assert client.get(path, headers=device).status_code == 401
    assert client.put(path, headers=other, json={"enabled": True}).status_code == 404
    assert client.put(path, headers=owner, json={"enabled": True}).status_code == 409

    with client.websocket_connect("/v1/ws/car", headers=device) as car:
        with client.websocket_connect("/v1/ws/mobile", headers=owner) as phone:
            phone.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
            phone.receive_json()

            def send(**fields):
                car.send_json(message("vehicle.state", {"observed_at": utc(time.time()), **fields}))
                assert phone.receive_json()["type"] == "vehicle.state"

            now = int(time.time())
            send(gps_position=position(now - 60))
            assert client.get(path, headers=owner).json()["points"] == []
            assert client.put(path, headers=owner, json={"enabled": True}).json() == {
                "enabled": True
            }
            assert client.get(path, headers=owner).json()["points"] == []
            send(gps_position=position(now - 30))
            assert client.get(path, headers=owner).json()["points"] == []

            async def simulate_elapsed_time():
                async with app.state.sessions() as db:
                    vehicle = await db.get(Vehicle, vid)
                    vehicle.gps_history_since = now - 32 * 86400
                    await db.commit()

            client.portal.call(simulate_elapsed_time)
            old_fix = position(now - 31 * 86400)
            send(gps_position=old_fix)
            old_window = {"start": old_fix["observed_at"], "end": utc(now - 31 * 86400 + 3600)}
            assert client.get(path, headers=owner, params=old_window).json()["points"] == [old_fix]
            first, second, third = (position(now - offset) for offset in (30, 20, 10))
            for fix in (first, first, position(now - 29), second, third, position(now - 25), None):
                send(gps_position=fix)
            response = client.get(path, headers=owner)
            assert response.headers["Cache-Control"] == "no-store"
            assert response.json() == {"enabled": True, "points": [first, second, third]}
            assert client.put(path, headers=owner, json={"enabled": True}).status_code == 200
            assert client.get(path, headers=owner).json()["points"] == [first, second, third]
            window = {"start": first["observed_at"], "end": second["observed_at"]}
            assert client.get(path, headers=owner, params=window).json()["points"] == [first]
            too_wide = {"start": utc(now - 27 * 3600), "end": utc(now)}
            assert client.get(path, headers=owner, params=too_wide).status_code == 422
            assert (
                client.get(path, headers=owner, params={"start": window["start"]}).status_code
                == 422
            )

            send()
            assert client.get(path, headers=owner).json() == {"enabled": False, "points": []}
            send(gps_position=position(time.time()))
            assert client.get(path, headers=owner).json() == {"enabled": False, "points": []}


@pytest.mark.parametrize("remove_vehicle", [False, True])
def test_gps_history_is_available_offline_and_removed_with_consent(client, app, remove_vehicle):
    owner = authorization(login(client)["access_token"])
    paired = pair(client, owner)
    vid = paired["vehicle_id"]
    path = f"/v1/vehicles/{vid}"
    archive = path + "/gps-history"

    with client.websocket_connect(
        "/v1/ws/car", headers=authorization(paired["device_credential"])
    ) as car:
        with client.websocket_connect("/v1/ws/mobile", headers=owner) as phone:
            phone.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
            phone.receive_json()
            car.send_json(
                message("vehicle.state", {"observed_at": utc(time.time()), "gps_position": None})
            )
            phone.receive_json()
            assert client.put(archive, headers=owner, json={"enabled": True}).status_code == 200
            fix = position(time.time())
            car.send_json(
                message("vehicle.state", {"observed_at": utc(time.time()), "gps_position": fix})
            )
            phone.receive_json()

    assert client.get(archive, headers=owner).json() == {"enabled": True, "points": [fix]}
    assert client.get(path, headers=owner).json()["gps_history_enabled"] is True
    if remove_vehicle:
        assert client.delete(path, headers=owner).status_code == 204
        assert client.get(archive, headers=owner).status_code == 404
    else:
        assert client.put(archive, headers=owner, json={"enabled": False}).json() == {
            "enabled": False
        }
        assert client.get(archive, headers=owner).json() == {"enabled": False, "points": []}
        assert client.get(path + "/state", headers=owner).json()["state"]["gps_position"] == fix

    async def stored_positions():
        async with app.state.sessions() as db:
            return (
                await db.scalars(
                    select(VehicleGpsPosition).where(VehicleGpsPosition.vehicle_id == vid)
                )
            ).all()

    assert not client.portal.call(stored_positions)


def test_gps_hotspots_rank_observed_dwell_and_skip_reporting_gaps(client, app):
    owner = authorization(login(client)["access_token"])
    other = authorization(login(client, "other@example.org")["access_token"])
    paired = pair(client, owner)
    vid = paired["vehicle_id"]
    path = f"/v1/vehicles/{vid}/gps-hotspots"
    assert client.get(path, headers=owner).json() == []
    assert client.get(path, headers=other).status_code == 404
    assert client.get(path, headers=authorization(paired["device_credential"])).status_code == 401
    assert client.get(path, headers=owner, params={"days": 31}).status_code == 422

    async def seed_fixes():
        now = int(time.time())
        older, recent = now - 2 * 86400, now - 3600
        fixes = [(older + seconds, -20.0, 8.0) for seconds in (0, 120)]
        fixes += [
            (recent + seconds, longitude, accuracy)
            for seconds, longitude, accuracy in (
                (0, 179.99995, 8.0),
                (60, -179.99995, 8.0),
                (120, 179.99995, 8.0),
                (500, -179.99995, 8.0),
                (560, 179.99995, 75.0),
                (590, 179.99995, 100.0),
                (620, 179.99995, 8.0),
                (630, 160.0, 8.0),
                (640, 150.0, 8.0),
            )
        ]
        async with app.state.sessions() as db:
            vehicle = await db.get(Vehicle, vid)
            vehicle.gps_history_since = older - 1
            db.add_all(
                VehicleGpsPosition(
                    vehicle_id=vid,
                    observed_at=stamp,
                    latitude_deg=10,
                    longitude_deg=longitude,
                    accuracy_m=accuracy,
                )
                for stamp, longitude, accuracy in fixes
            )
            await db.commit()

    client.portal.call(seed_fixes)
    response = client.get(path, headers=owner)
    assert response.headers["Cache-Control"] == "no-store"
    assert response.json() == [
        {"latitude_deg": 10.0, "longitude_deg": 179.99995, "seconds": 180},
        {"latitude_deg": 10.0, "longitude_deg": -20.0, "seconds": 120},
    ]
    assert client.get(path, headers=owner, params={"days": 1}).json() == response.json()[:1]
