from __future__ import annotations

from contextlib import contextmanager

from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session, sessionmaker

from ..agent.errors import NotConfigured
from .models import Base, MemoryItem


class Database:
    def __init__(self, url: str, mode: str, clock):
        self.engine = create_engine(url)
        if self.engine.dialect.name == "sqlite":
            @event.listens_for(self.engine, "connect")
            def _pragma(conn, _):
                conn.execute("PRAGMA foreign_keys=ON")
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA busy_timeout=10000")
        Base.metadata.create_all(self.engine)
        self._maker = sessionmaker(self.engine, expire_on_commit=False)
        with self.session() as s:
            row = s.scalar(select(MemoryItem).where(MemoryItem.category == "system", MemoryItem.key == "mode"))
            if row is None:
                s.add(MemoryItem(category="system", key="mode", version=1, value={"mode": mode}, created_at=clock.now()))
            elif row.value["mode"] != mode:
                raise NotConfigured(
                    f"Database ini milik mode '{row.value['mode']}', bukan '{mode}'. "
                    "Gunakan DATABASE_URL terpisah per mode agar data tiruan tidak tercampur.")

    @contextmanager
    def session(self):
        s: Session = self._maker()
        try:
            yield s
            s.commit()
        except BaseException:
            s.rollback()
            raise
        finally:
            s.close()
