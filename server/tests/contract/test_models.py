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
