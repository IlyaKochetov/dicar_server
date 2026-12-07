import asyncio
import time
from unittest.mock import AsyncMock

import pytest

from dicar_server.ws.registry import Connection


async def test_send_deadline_includes_waiting_for_other_sender():
    socket = AsyncMock()
    connection = Connection(socket)
    async with connection.send_lock:
        started = time.monotonic()
        with pytest.raises(TimeoutError):
            await asyncio.wait_for(connection.send("heartbeat", {}), timeout=6)
        assert time.monotonic() - started < 5.5
    socket.send_json.assert_not_awaited()


async def test_send_preserves_envelope():
    socket = AsyncMock()
    await Connection(socket).send("heartbeat", {})
    data = socket.send_json.call_args.args[0]
    assert data["version"] == 1
    assert data["type"] == "heartbeat"
    assert data["payload"] == {}
    assert data["message_id"] and data["timestamp"].endswith("Z")
