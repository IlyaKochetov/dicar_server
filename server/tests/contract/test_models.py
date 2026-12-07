import secrets
import time

import pytest
from pydantic import ValidationError

from dicar_server.config import Settings
from dicar_server.models.protocol import State, utc


def test_charging_contract():
    state = State(observed_at=utc(time.time()), charging_status="charging", soc_percent=68.0)
    assert state.model_dump()["charge_connector_connected"] is None
    assert State.model_json_schema()["additionalProperties"] is False
    for value in (
        {"soc_percent": 101},
        {"soc_percent": True},
        {"gps": [1, 2]},
        {"charging_status": "充电"},
        {"soc_percent": "68"},
    ):
        with pytest.raises(ValidationError):
            State(observed_at=utc(time.time()), **value)


def test_head_unit_observations_are_optional_and_strictly_allowlisted():
    observed = "2026-12-07T12:00:00Z"
    gps = {"observed_at": observed, "latitude_deg": -90, "longitude_deg": 180}
    hardware = {"observed_at": observed, "device_model": "Example", "uptime_s": 0}

    def parse(**payload):
        return State.model_validate({"observed_at": observed, **payload}).model_dump(mode="json")

    data = parse(gps_position=gps, hardware_info=hardware)
    assert data["gps_position"]["latitude_deg"] == -90
    assert data["hardware_info"]["uptime_s"] == 0
    assert "gps_position" not in parse()
    assert "hardware_info" not in parse()
    assert parse(gps_position=None, hardware_info=None)["hardware_info"] is None

    for bad_field in (
        {"latitude_deg": -91},
        {"longitude_deg": 181},
        {"latitude_deg": "0"},
        {"accuracy_m": -0.5},
        {"accuracy_m": float("inf")},
        {"observed_at": "2026-12-07T12:00:00"},
        {"observed_at": "2026-12-07T12:00:00+01:00"},
        {"observed_at": "1796644800"},
        {"observed_at": 1796644800},
        {"altitude_m": 1},
    ):
        with pytest.raises(ValidationError):
            parse(gps_position={**gps, **bad_field})

    for bad_field in (
        {"serial_number": "device-123"},
        {"device_model": "a" * 129},
        {"cpu_usage_percent": 101},
        {"ram_total_bytes": -1},
        {"ram_available_bytes": 1.5},
        {"uptime_s": True},
        {"max_temperature_c": float("nan")},
    ):
        with pytest.raises(ValidationError):
            parse(hardware_info={**hardware, **bad_field})

    for field in ("gps_position", "hardware_info"):
        with pytest.raises(ValidationError):
            parse(quality={field: "measured"})


def test_secure_configuration():
    for options in (
        {"public_url": "http://example.org"},
        {"workers": 2},
        {"registration_mode": "open_verified"},
        {"secret_key": "x" * 64},
    ):
        with pytest.raises(ValidationError):
            Settings(
                **{
                    "public_url": "https://example.org",
                    "secret_key": secrets.token_hex(32),
                    **options,
                }
            )
