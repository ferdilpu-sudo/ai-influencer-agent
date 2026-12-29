from __future__ import annotations

import secrets
from contextlib import contextmanager
from datetime import timedelta

from sqlalchemy import delete, insert, update
from sqlalchemy.exc import IntegrityError

from ..agent.errors import InfluencerError
from ..database.models import Lease


class Busy(InfluencerError):
    pass


@contextmanager
def lease(app, name: str = "agent", hours: float = 1):
    """Satu proses aktif pada satu waktu. Kedaluwarsa otomatis bila proses mati; `renew` memperpanjang."""
    me, now = secrets.token_hex(8), app.clock.now()
    with app.db.session() as s:
        s.execute(delete(Lease).where(Lease.name == name, Lease.expires_at < now))
    try:
        with app.db.session() as s:
            s.execute(insert(Lease).values(name=name, holder=me, expires_at=now + timedelta(hours=hours)))
    except IntegrityError as e:
        raise Busy("Proses agen lain sedang berjalan") from e

    def renew() -> None:
        with app.db.session() as s:
            n = s.execute(update(Lease).where(Lease.name == name, Lease.holder == me)
                          .values(expires_at=app.clock.now() + timedelta(hours=hours))).rowcount
        if not n:
            raise Busy("Lease direbut proses lain; berhenti agar tidak bekerja ganda")
    try:
        yield renew
    finally:
        with app.db.session() as s:
            s.execute(delete(Lease).where(Lease.name == name, Lease.holder == me))
