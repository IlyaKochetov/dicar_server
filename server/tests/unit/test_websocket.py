import json
from collections import deque
from unittest.mock import AsyncMock

import pytest

from dicar_server.ws.routes import receive

NOW = 1800000000.0


def frame(timestamp=NOW, **overrides):
    from uuid import uuid4

    from dicar_server.models.protocol import utc

    return {
        "version": 1,
        "type": "heartbeat",
        "message_id": str(uuid4()),
        "timestamp": utc(timestamp),
        "payload": {},
        **overrides,
    }


async def parse(data, seen=None, last_timestamp=0):
    socket = AsyncMock()
    socket.receive.return_value = {"type": "websocket.receive", "text": json.dumps(data)}
    return await receive(socket, seen if seen is not None else deque(maxlen=1024), last_timestamp)


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    monkeypatch.setattr("dicar_server.ws.routes.time.time", lambda: NOW)


@pytest.mark.parametrize("offset", [-60, 0, 60])
async def test_timestamp_tolerance_accepts_boundary(offset):
    result, stamp = await parse(frame(NOW + offset))
    assert result.type == "heartbeat"
    assert stamp == NOW + offset


@pytest.mark.parametrize("offset", [-60.001, 60.001])
async def test_outside_timestamp_tolerance_closes(offset):
    with pytest.raises(ValueError):
        await parse(frame(NOW + offset))


async def test_sequence_and_duplicate_detection():
    data = frame()
    seen = deque(maxlen=1024)
    message, stamp = await parse(data, seen, NOW)
    assert str(message.message_id) in seen
    duplicate, stamp = await parse(data, seen, stamp)
    assert duplicate is None and stamp == NOW
    with pytest.raises(ValueError):
        await parse(frame(NOW - 1), seen, stamp)


async def test_message_size_accepts_exact_limit_and_rejects_larger():
    data = frame(payload={"padding": ""})
    data["payload"]["padding"] = "x" * (32768 - len(json.dumps(data).encode()))
    result, _ = await parse(data)
    assert result.payload["padding"]
    data["payload"]["padding"] += "x"
    with pytest.raises(ValueError, match="message too large"):
        await parse(data)


@pytest.mark.parametrize("version", [0, 2, "1"])
async def test_unsupported_version_rejected(version):
    with pytest.raises(ValueError):
        await parse(frame(version=version))
