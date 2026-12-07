import time
from uuid import uuid4

import pytest
from conftest import authorization, login, message, pair
from starlette.websockets import WebSocketDisconnect

from dicar_server.models.protocol import utc


def test_command_idempotency_and_readback(client):
    headers = authorization(login(client)["access_token"])
    paired = pair(client, headers)
    vid = paired["vehicle_id"]
    endpoint = f"/v1/vehicles/{vid}/commands"
    command_headers = {**headers, "Idempotency-Key": str(uuid4())}
    body = {"action": "climate.power", "parameters": {"enabled": True}}
    with client.websocket_connect(
        "/v1/ws/car", headers=authorization(paired["device_credential"])
    ) as car:
        with client.websocket_connect("/v1/ws/mobile", headers=headers) as phone:
            phone.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
            phone.receive_json()
            car.send_json(
                message(
                    "vehicle.capabilities", {"actions": ["climate.power"], "remote_enabled": True}
                )
            )
            car.send_json(
                message(
                    "vehicle.state",
                    {
                        "observed_at": utc(time.time()),
                        "gear": "P",
                        "speed_kmh": 0.0,
                        "source": "byd_auto",
                        "quality": {"speed_kmh": "measured", "gear": "measured"},
                    },
                )
            )
            phone.receive_json()
            response = client.post(endpoint, headers=command_headers, json=body)
            assert response.status_code == 202, response.text
            sent = car.receive_json()
            assert sent["type"] == "command.execute"
            cid = response.json()["command_id"]
            assert sent["payload"]["command_id"] == cid
            duplicate = client.post(endpoint, headers=command_headers, json=body)
            assert duplicate.json()["command_id"] == cid
            assert (
                client.post(
                    endpoint,
                    headers=command_headers,
                    json={"action": "climate.power", "parameters": {"enabled": False}},
                ).status_code
                == 409
            )
            car.send_json(
                message("command.result", {"command_id": cid, "status": "sent_unconfirmed"})
            )
            assert phone.receive_json()["payload"]["status"] == "sent_unconfirmed"
            assert (
                client.get(endpoint + "/" + cid, headers=headers).json()["status"]
                == "sent_unconfirmed"
            )
            # No second execute message was sent for the duplicate request.
            car.send_json(
                message(
                    "vehicle.state",
                    {"observed_at": utc(time.time()), "gear": "D", "speed_kmh": 0.0},
                )
            )
            phone.receive_json()
            assert (
                client.post(
                    endpoint, headers={**headers, "Idempotency-Key": str(uuid4())}, json=body
                ).status_code
                == 409
            )


def test_temperature_step_and_untrusted_safety_readings(client):
    headers = authorization(login(client)["access_token"])
    paired = pair(client, headers)
    vid = paired["vehicle_id"]
    endpoint = f"/v1/vehicles/{vid}/commands"
    with client.websocket_connect(
        "/v1/ws/car", headers=authorization(paired["device_credential"])
    ) as car:
        with client.websocket_connect("/v1/ws/mobile", headers=headers) as phone:
            phone.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
            phone.receive_json()
            car.send_json(
                message(
                    "vehicle.capabilities",
                    {
                        "actions": ["climate.temperature"],
                        "temperature_min_c": 16.0,
                        "temperature_max_c": 30.0,
                        "temperature_step_c": 0.5,
                        "remote_enabled": True,
                    },
                )
            )

            def publish(source, quality):
                car.send_json(
                    message(
                        "vehicle.state",
                        {
                            "observed_at": utc(time.time()),
                            "source": source,
                            "quality": quality,
                            "gear": "P",
                            "speed_kmh": 0.0,
                        },
                    )
                )
                phone.receive_json()

            def submit(celsius):
                return client.post(
                    endpoint,
                    headers={**headers, "Idempotency-Key": str(uuid4())},
                    json={
                        "action": "climate.temperature",
                        "parameters": {"zone": "driver", "celsius": celsius},
                    },
                )

            measured = {"gear": "measured", "speed_kmh": "measured"}
            publish("mock", measured)
            assert submit(22.0).status_code == 409
            publish("byd_auto", {"gear": "unknown", "speed_kmh": "derived"})
            assert submit(22.0).status_code == 409
            publish("byd_auto", measured)
            for invalid in (22.25, 30.5):
                assert submit(invalid).status_code == 422
            response = submit(22.5)
            assert response.status_code == 202, response.text
            payload = car.receive_json()["payload"]
            assert payload["parameters"] == {"zone": "driver", "celsius": 22.5}
            for excluded in (
                "climate.fan",
                "climate.wind",
                "climate.cycle",
                "seat.heat",
                "glass.open",
                "quick.cool",
            ):
                assert (
                    client.post(
                        endpoint,
                        headers={**headers, "Idempotency-Key": str(uuid4())},
                        json={"action": excluded, "parameters": {}},
                    ).status_code
                    == 422
                )


def test_foreign_and_expired_results_cannot_confirm_command(client, app):
    from sqlalchemy import update

    from dicar_server.db.models import Command

    headers = authorization(login(client)["access_token"])
    paired = pair(client, headers)
    foreign = pair(client, headers)
    vid = paired["vehicle_id"]
    endpoint = f"/v1/vehicles/{vid}/commands"
    with client.websocket_connect(
        "/v1/ws/car", headers=authorization(paired["device_credential"])
    ) as car:
        with client.websocket_connect("/v1/ws/mobile", headers=headers) as phone:
            phone.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
            phone.receive_json()
            car.send_json(
                message(
                    "vehicle.capabilities", {"actions": ["climate.power"], "remote_enabled": True}
                )
            )
            car.send_json(
                message(
                    "vehicle.state",
                    {
                        "observed_at": utc(time.time()),
                        "gear": "P",
                        "speed_kmh": 0.0,
                        "source": "byd_auto",
                        "quality": {"speed_kmh": "measured", "gear": "measured"},
                    },
                )
            )
            phone.receive_json()
            response = client.post(
                endpoint,
                headers={**headers, "Idempotency-Key": str(uuid4())},
                json={"action": "climate.power", "parameters": {"enabled": True}},
            )
            assert response.status_code == 202
            cid = response.json()["command_id"]
            assert car.receive_json()["payload"]["command_id"] == cid
            with client.websocket_connect(
                "/v1/ws/car", headers=authorization(foreign["device_credential"])
            ) as other_car:
                other_car.send_json(
                    message("command.result", {"command_id": cid, "status": "confirmed"})
                )
                with pytest.raises(WebSocketDisconnect):
                    other_car.receive_json()
            assert client.get(endpoint + "/" + cid, headers=headers).json()["status"] == "delivered"

            async def expire():
                async with app.state.sessions() as db:
                    await db.execute(
                        update(Command).where(Command.id == cid).values(expires_at=time.time() - 1)
                    )
                    await db.commit()

            client.portal.call(expire)
            car.send_json(message("command.result", {"command_id": cid, "status": "confirmed"}))
            assert phone.receive_json()["payload"]["status"] == "expired"
            assert client.get(endpoint + "/" + cid, headers=headers).json()["status"] == "expired"
