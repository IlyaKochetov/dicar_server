import time

from conftest import authorization, login, message, pair

from dicar_server.db.models import VehicleState
from dicar_server.models.protocol import EXTENDED_FIELDS, utc


def test_owner_opt_in_controls_storage_and_relay(client, app):
    headers = authorization(login(client)["access_token"])
    other = authorization(login(client, "other@example.org")["access_token"])
    paired = pair(client, headers)
    vid = paired["vehicle_id"]
    url = f"/v1/vehicles/{vid}"
    assert client.get(url, headers=headers).json()["extended_sharing_enabled"] is False
    assert (
        client.put(
            url + "/sharing", headers=other, json={"extended_sharing_enabled": True}
        ).status_code
        == 404
    )
    assert (
        client.put(
            url + "/sharing", headers=headers, json={"extended_sharing_enabled": "true"}
        ).status_code
        == 422
    )

    async def stored():
        async with app.state.sessions() as db:
            return (await db.get(VehicleState, vid)).snapshot

    with client.websocket_connect(
        "/v1/ws/car", headers=authorization(paired["device_credential"])
    ) as car:
        with client.websocket_connect("/v1/ws/mobile", headers=headers) as phone:
            phone.send_json(message("vehicle.subscribe", {"vehicle_id": vid}))
            phone.receive_json()

            def upload():
                car.send_json(
                    message(
                        "vehicle.state",
                        {
                            "observed_at": utc(time.time()),
                            "source": "di_plus",
                            "soc_percent": 68.0,
                            **dict.fromkeys(EXTENDED_FIELDS, 1.0),
                            "quality": dict.fromkeys(EXTENDED_FIELDS, "measured"),
                        },
                    )
                )
                return phone.receive_json()["payload"]["state"]

            def assert_private_absent(data):
                assert not EXTENDED_FIELDS & data.keys()
                assert not EXTENDED_FIELDS & data["quality"].keys()
                assert data["soc_percent"] == 68.0

            assert_private_absent(upload())
            assert_private_absent(client.portal.call(stored))
            assert_private_absent(client.get(url + "/state", headers=headers).json()["state"])
            assert (
                client.put(
                    url + "/sharing", headers=headers, json={"extended_sharing_enabled": True}
                ).status_code
                == 200
            )
            phone.receive_json()  # Consent alone does not recover discarded measurements.
            state = upload()
            assert EXTENDED_FIELDS <= state.keys()
            assert EXTENDED_FIELDS <= client.portal.call(stored).keys()
            assert (
                EXTENDED_FIELDS
                <= client.get(url + "/state", headers=headers).json()["state"].keys()
            )
            assert (
                client.put(
                    url + "/sharing", headers=headers, json={"extended_sharing_enabled": False}
                ).status_code
                == 200
            )
            assert_private_absent(phone.receive_json()["payload"]["state"])
            assert_private_absent(client.portal.call(stored))
            assert_private_absent(upload())
