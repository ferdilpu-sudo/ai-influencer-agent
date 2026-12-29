from __future__ import annotations

import time
from datetime import datetime, timedelta, timezone


class Clock:
    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def sleep(self, seconds: float) -> None:
        time.sleep(seconds)


class SimClock(Clock):
    """Jam simulasi untuk tes dan `influencer simulate`."""

    def __init__(self, start: datetime | None = None):
        self._now = start or datetime(2027, 1, 4, 0, 0, tzinfo=timezone.utc)

    def now(self) -> datetime:
        return self._now

    def sleep(self, seconds: float) -> None:
        self._now += timedelta(seconds=seconds)

    def advance(self, **kw) -> None:
        self._now += timedelta(**kw)
