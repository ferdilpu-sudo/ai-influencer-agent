from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

LEAD = timedelta(minutes=10)


def next_slot(now: datetime, tz: str, hours: list[int], taken: list[datetime], per_day: int, explore_hour: int | None = None) -> datetime:
    """Slot terdekat yang masih kosong, maksimum `per_day` per hari lokal."""
    zone = ZoneInfo(tz)
    local, busy = now.astimezone(zone), [t.astimezone(zone) for t in taken]
    for offset in range(120):
        day = (local + timedelta(days=offset)).date()
        today = [b for b in busy if b.date() == day]
        if len(today) >= max(per_day, 1):
            continue
        options = ([explore_hour] if explore_hour is not None else []) + list(hours)
        options += [h for h in range(9, 22) if h not in options]    # cadangan bila jam favorit penuh
        for h in options:
            t = datetime(day.year, day.month, day.day, h, tzinfo=zone)
            if t > local + LEAD and all(abs((t - b).total_seconds()) >= 3600 for b in today):
                return t.astimezone(timezone.utc)
    raise RuntimeError("tidak ada slot kosong dalam 120 hari")
