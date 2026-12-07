from types import SimpleNamespace
from unittest.mock import MagicMock
from urllib.error import URLError

import pytest

from dicar_server import healthcheck


def probe(monkeypatch, response):
    monkeypatch.setattr(healthcheck, "Settings", lambda: SimpleNamespace(secret_key="test-key"))
    opener = MagicMock()
    if isinstance(response, Exception):
        opener.open.side_effect = response
    else:
        opener.open.return_value.__enter__.return_value.status = response
    monkeypatch.setattr(healthcheck, "build_opener", lambda *_: opener)


def test_healthy_probe_succeeds(monkeypatch):
    probe(monkeypatch, 200)
    healthcheck.main()


@pytest.mark.parametrize("response", [201, 503, URLError("unreachable"), TimeoutError(), OSError()])
def test_unready_probe_exits_unsuccessfully(monkeypatch, response, capsys):
    probe(monkeypatch, response)
    with pytest.raises(SystemExit) as error:
        healthcheck.main()
    assert error.value.code == 1
    assert capsys.readouterr() == ("", "")
