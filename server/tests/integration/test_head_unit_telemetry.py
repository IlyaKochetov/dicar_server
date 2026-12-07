import time

import pytest
from conftest import authorization, login, message, pair
from starlette.websockets import WebSocketDisconnect

from dicar_server.db.models import VehicleState
from dicar_server.models.protocol import utc


def test_head_unit_telemetry_replaces_latest_snapshot(client, app):
    fields = {"gps_position", "hardware_info"}
    assert fields <= set(client.get("/.well-known/dicar").json()["capabilities"])
    owner = authorization(login(client)["access_token"])
    other = authorization(login(client, "other@example.org")["access_token"])
    paired = pair(client, owner)
    car_auth = authorization(paired["device_credential"])
    vid = paired["vehicle_id"]
    path = f"/v1/vehicles/{vid}"
    observed = utc(time.time() - 45)
    gps = {
        "observed_at": observed,
        "latitude_deg": 0.0,
        "longitude_deg": 25.0,
        "accuracy_m": 8.0,
    }
    hardware = {"observed_at": observed, "cpu_usage_percent": 20.0, "ram_total_bytes": 4096}

    async def stored():
        async with app.state.sessions() as db:
            record = await db.get(VehicleState, vid)
            return record.snapshot if record else None

    with client.websocket_connect("/v1/ws/car", headers=car_auth) as car:
        with client.websocket_connect("/v1/ws/mobile", headers=owner) as phone:
            phone.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
            assert phone.receive_json()["payload"]["state"] is None

            def upload(**optional):
                car.send_json(
                    message(
                        "vehicle.state",
                        {"observed_at": utc(time.time()), "soc_percent": 68.0, **optional},
                    )
                )
                event = phone.receive_json()
                assert event["type"] == "vehicle.state"
                payload = event["payload"]
                assert payload["online"] and not payload["stale"]
                result = payload["state"]
                assert result["soc_percent"] == 68.0
                assert fields & result.keys() == optional.keys()
                assert result == client.portal.call(stored)
                assert result == client.get(path + "/state", headers=owner).json()["state"]
                return result

            upload()
            assert upload(gps_position=gps)["gps_position"] == gps
            data = upload(gps_position=gps, hardware_info=hardware)
            assert data["gps_position"]["observed_at"] == observed
            assert data["hardware_info"]["observed_at"] == observed
            assert data["hardware_info"]["ram_total_bytes"] == 4096

            assert client.get(path + "/state", headers=other).status_code == 404
            assert client.get(path + "/state", headers=car_auth).status_code == 401
            assert not fields & client.get(path, headers=owner).json()["state"].keys()
            assert not fields & client.get("/v1/vehicles", headers=owner).json()[0]["state"].keys()
            with client.websocket_connect("/v1/ws/mobile", headers=owner) as subscriber:
                subscriber.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
                assert subscriber.receive_json()["payload"]["state"] == data
            with client.websocket_connect("/v1/ws/mobile", headers=other) as outsider:
                outsider.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
                with pytest.raises(WebSocketDisconnect):
                    outsider.receive_json()

            assert (
                client.put(
                    path + "/sharing", headers=owner, json={"extended_sharing_enabled": False}
                ).status_code
                == 200
            )
            assert phone.receive_json()["payload"]["state"] == data

            assert upload(gps_position=None)["gps_position"] is None
            upload(hardware_info=hardware)
            upload()
            upload(gps_position=gps, hardware_info=hardware)

    offline = client.get(path + "/state", headers=owner).json()
    assert offline["stale"] and not offline["online"]
    assert offline["state"]["gps_position"] == gps
    assert client.delete(path, headers=owner).status_code == 204
    assert client.portal.call(stored) is None


@pytest.mark.parametrize("field", ["gps_position", "hardware_info"])
def test_future_head_unit_observation_does_not_replace_snapshot(client, field):
    owner = authorization(login(client)["access_token"])
    paired = pair(client, owner)
    vid = paired["vehicle_id"]
    path = f"/v1/vehicles/{vid}/state"
    with client.websocket_connect(
        "/v1/ws/car", headers=authorization(paired["device_credential"])
    ) as car:
        with client.websocket_connect("/v1/ws/mobile", headers=owner) as phone:
            phone.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
            phone.receive_json()
            car.send_json(
                message("vehicle.state", {"observed_at": utc(time.time()), "soc_percent": 68.0})
            )
            previous = phone.receive_json()["payload"]["state"]
            observation = {"observed_at": utc(time.time() + 10)}
            if field == "gps_position":
                observation.update(latitude_deg=0.0, longitude_deg=0.0)
            car.send_json(
                message("vehicle.state", {"observed_at": utc(time.time()), field: observation})
            )
            with pytest.raises(WebSocketDisconnect) as error:
                car.receive_json()
            assert error.value.code == 1008
            assert client.get(path, headers=owner).json()["state"] == previous
