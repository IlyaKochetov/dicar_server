import time
from collections import OrderedDict, deque

from fastapi import HTTPException


class Limiter:
    """Bounded process-local limiter; deployment is restricted to one process."""

    def __init__(self):
        self.windows: OrderedDict[str, deque] = OrderedDict()

    def check(self, key: str, limit: int, period: int = 60):
        now = time.monotonic()
        if key not in self.windows:
            if len(self.windows) >= 10000:
                # Fail closed rather than evicting active abuse counters.
                expired = [k for k, v in self.windows.items() if not v or v[-1] < now - 3600]
                for old in expired:
                    del self.windows[old]
                if len(self.windows) >= 10000:
                    raise HTTPException(429, "rate_limit_capacity")
            self.windows[key] = deque()
        window = self.windows[key]
        while window and window[0] <= now - period:
            window.popleft()
        if len(window) >= limit:
            raise HTTPException(429, "rate_limited", headers={"Retry-After": str(period)})
        window.append(now)
