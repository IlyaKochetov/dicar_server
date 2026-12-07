"""Container readiness probe; credentials stay out of process arguments and output."""

import sys
from urllib.error import URLError
from urllib.request import ProxyHandler, Request, build_opener

from dicar_server.config import Settings


def main() -> None:
    request = Request(
        "http://127.0.0.1:8000/readyz",
        headers={"Authorization": "Bearer " + Settings().secret_key},
    )
    try:
        with build_opener(ProxyHandler({})).open(request, timeout=7) as response:
            if response.status != 200:
                raise SystemExit(1)
    except (URLError, TimeoutError, OSError):
        sys.exit(1)


if __name__ == "__main__":
    main()
