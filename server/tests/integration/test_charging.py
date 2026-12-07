import time
from uuid import uuid4

from conftest import authorization, login, pair

from dicar_server.models.protocol import utc


def message(kind, payload):
    return {
        "version": 1,
        "type": kind,
        "message_id": str(uuid4()),
        "timestamp": utc(time.time()),
        "payload": payload,
    }


def test_charging_relay_and_offline_cache(client):
    headers = authorization(login(client)["access_token"])
    paired = pair(client, headers)
    vid = paired["vehicle_id"]
    path = f"/v1/vehicles/{vid}/state"
    with client.websocket_connect(
        "/v1/ws/car", headers=authorization(paired["device_credential"])
    ) as car:
        with client.websocket_connect("/v1/ws/mobile", headers=headers) as phone:
            phone.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
            initial = phone.receive_json()["payload"]
            assert initial["online"] and initial["stale"] and initial["state"] is None
            for status, percent, connector in [
                ("charging", 68.0, True),
                ("complete", 100.0, True),
                ("not_charging", 100.0, False),
            ]:
                car.send_json(
                    message(
                        "vehicle.state",
                        {
                            "observed_at": utc(time.time()),
                            "soc_percent": percent,
                            "source": "byd_auto",
                            "battery_current_a": -12.0 if status == "charging" else 0.0,
                            "battery_power_kw": -4.8 if status == "charging" else 0.0,
                            "quality": {
                                "battery_current_a": "measured",
                                "battery_power_kw": "derived",
                            },
                            "charging_status": status,
                            "charge_connector_connected": connector,
                        },
                    )
                )
                result = phone.receive_json()
                assert result["type"] == "vehicle.state"
                payload = result["payload"]
                assert payload["state"]["charging_status"] == status
                assert payload["state"]["soc_percent"] == percent
                assert payload["state"]["battery_current_a"] == (
                    -12.0 if status == "charging" else 0.0
                )
                assert payload["state"]["battery_power_kw"] == (
                    -4.8 if status == "charging" else 0.0
                )
                assert payload["state"]["quality"]["battery_power_kw"] == "derived"
                assert payload["state"]["charge_connector_connected"] == connector
                assert payload["state"]["electric_range_km"] is None
                assert payload["online"] and not payload["stale"]
                assert payload["observed_at"] and payload["received_at"]
                assert client.get(path, headers=headers).json()["state"] == payload["state"]
    cached = client.get(path, headers=headers).json()
    assert cached["connection"] == "offline" and cached["state"]["soc_percent"] == 100
    assert (
        client.post(
            f"/v1/vehicles/{vid}/commands",
            headers={**headers, "Idempotency-Key": str(uuid4())},
            json={"action": "climate.power", "parameters": {"enabled": True}},
        ).status_code
        == 409
    )


def test_old_charging_reading_is_stale(client):
    headers = authorization(login(client)["access_token"])
    paired = pair(client, headers)
    vid = paired["vehicle_id"]
    with client.websocket_connect(
        "/v1/ws/car", headers=authorization(paired["device_credential"])
    ) as car:
        with client.websocket_connect("/v1/ws/mobile", headers=headers) as phone:
            phone.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
            phone.receive_json()
            car.send_json(
                message(
                    "vehicle.state",
                    {"observed_at": utc(time.time() - 31), "charging_status": "charging"},
                )
            )
            state = phone.receive_json()["payload"]
            assert state["online"] and state["stale"]
            assert state["state"]["soc_percent"] is None
            assert state["connection"] == "online_with_stale_state"
