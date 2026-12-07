import json
import time
from pathlib import Path

import pytest
from pydantic import ValidationError

from dicar_server.models.protocol import EXTENDED_FIELDS, Capabilities, State, Temperature, utc

DOCS = Path(__file__).resolve().parents[3] / "docs"


def test_every_catalog_field_has_explicit_schema():
    catalog = (DOCS / "remote-vehicle-catalog.md").read_text(encoding="utf-8")
    table = catalog.split("| Group |", 1)[1].split("Wheel and window", 1)[0]
    names = set()
    for row in table.splitlines():
        columns = row.split("|")
        if len(columns) >= 5 and not columns[1].strip().startswith("---"):
            names.update(field.strip() for field in columns[2].split(","))
    assert set(State.model_fields) == names | {
        "observed_at",
        "source",
        "quality",
        "gps_position",
        "hardware_info",
    }
    example = json.loads((DOCS / "examples/vehicle-state-v1.json").read_text(encoding="utf-8"))
    state = State.model_validate(example["payload"])
    assert state.model_dump(mode="json") == example["payload"]
    assert not EXTENDED_FIELDS & state.model_dump().keys()
    assert state.battery_current_a == -12.0 and state.battery_power_kw == -4.8


@pytest.mark.parametrize(
    "payload",
    [
        {"doors": {"fl": "false"}},
        {"doors": {"serial": "secret"}},
        {"windows_percent": {"fl": 101}},
        {"tire_pressure_kpa": {"fl": True}},
        {"radar": {"front_left": 7}},
        {"radar": {"front_left": True}},
        {"fan_level": 8},
        {"driver_heat_level": 4},
        {"passenger_vent_level": -1},
        {"wind_mode": "raw"},
        {"gear": "Q"},
        {"work_mode": "EV"},
        {"drive_mode": "SPORT"},
        {"source": "fake"},
        {"battery_power_kw": float("nan")},
        {"charge_connector_connected": 1},
        {"quality": {"vin": "measured"}},
        {"quality": {"soc_percent": "optimistic"}},
    ],
)
def test_invalid_catalog_values_are_rejected(payload):
    with pytest.raises(ValidationError):
        State(observed_at=utc(time.time()), **payload)


def test_null_and_nested_readings():
    state = State(
        observed_at=utc(time.time()),
        gear="S",
        doors={"trunk": True},
        radar={"front_left": 0, "right": 14},
        windows_percent={"fl": 0},
        tire_temp_c={"fl": -10.0},
    )
    data = state.model_dump(mode="json")
    assert data["doors"] == {
        "fl": None,
        "fr": None,
        "rl": None,
        "rr": None,
        "hood": None,
        "trunk": True,
    }
    assert data["radar"]["front_left"] == 0
    assert data["radar"]["right"] == 14
    assert data["windows_percent"]["fr"] is None
    assert data["soc_percent"] is None
    assert data["charging_status"] is None


def test_legacy_snapshots_have_no_invented_provenance():
    state = State(
        observed_at=utc(time.time()),
        range_km=290,
        cabin_temp_c=21.5,
        climate_target_c=22,
        connector_status="connected",
        source="vehicle_repository",
        quality="valid",
        charging_status="unknown",
        gear="unknown",
    )
    data = state.model_dump()
    assert data["electric_range_km"] == 290
    assert data["inside_temp_c"] == 21.5 and data["driver_target_c"] == 22
    assert data["charge_connector_connected"] is True
    assert data["source"] is None and data["quality"] == {}
    assert data["charging_status"] is None and data["gear"] is None
    assert "range_km" not in data
    assert Temperature(zone="driver", temperature_c=22).model_dump() == {
        "zone": "driver",
        "celsius": 22.0,
    }


def test_temperature_grid():
    caps = Capabilities(
        actions=["climate.temperature"],
        temperature_min_c=16.0,
        temperature_max_c=30.0,
        temperature_step_c=0.5,
    )
    assert caps.supports_temperature(22.5)
    assert not caps.supports_temperature(22.25)
    assert not caps.supports_temperature(30.5)
    caps = Capabilities(
        actions=["climate.temperature"],
        temperature_min_c=16.1,
        temperature_max_c=30.1,
        temperature_step_c=0.1,
    )
    assert caps.supports_temperature(16.3)
    assert not caps.supports_temperature(16.35)
    with pytest.raises(ValidationError):
        Capabilities(
            actions=["climate.temperature"], temperature_min_c=16.0, temperature_max_c=30.0
        )


def test_serialized_schema_preserves_explicit_state_fields():
    schema = State.model_json_schema(mode="serialization")
    assert set(schema["properties"]) == set(State.model_fields)
    assert schema["additionalProperties"] is False
