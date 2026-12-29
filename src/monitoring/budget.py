"""Buku kas. Pola: reserve(estimasi maksimum) -> panggil API -> settle(biaya nyata) / release()."""
from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text

from ..agent.config import BudgetConfig
from ..agent.errors import BudgetExceeded
from ..database.models import LedgerEntry
from ..database.session import Database
from .killswitch import KillSwitch


class Budget:
    def __init__(self, cfg: BudgetConfig, db: Database, clock, kill: KillSwitch, tz: str):
        self.cfg, self.db, self.clock, self.kill, self.tz = cfg, db, clock, kill, ZoneInfo(tz)

    def _day_start(self) -> datetime:
        return self.clock.now().astimezone(self.tz).replace(hour=0, minute=0, second=0, microsecond=0)

    def _spent(self, s, since: datetime, category: str | None = None) -> float:
        q = select(func.coalesce(func.sum(LedgerEntry.amount), 0.0)).where(
            LedgerEntry.created_at >= since, LedgerEntry.status != "released")
        if category:
            q = q.where(LedgerEntry.category == category)
        return float(s.scalar(q))

    def _room(self, s, category: str) -> dict[str, float]:
        day = self._day_start()
        return {
            "harian": self.cfg.daily_limit - self._spent(s, day),
            "bulanan": self.cfg.monthly_limit - self._spent(s, day.replace(day=1)),
            f"harian {category}": self.cfg.daily_by_category.get(category, self.cfg.daily_limit) - self._spent(s, day, category),
        }

    def remaining(self, category: str) -> float:
        with self.db.session() as s:
            return max(0.0, min(self._room(s, category).values()))

    def reserve(self, category: str, provider: str, estimate: float, note: str = "", content_id: int | None = None) -> int:
        self.kill.ensure_running()
        cap = {"image": self.cfg.max_image_cost, "video": self.cfg.max_video_cost}.get(category)
        if cap is not None and estimate > cap + 1e-9:
            raise BudgetExceeded(f"{provider}: estimasi ${estimate:.3f} melebihi batas per {category} ${cap:.3f}")
        with self.db.session() as s:
            # Cek + tulis harus atomik supaya dua proses tidak sama-sama lolos.
            if s.bind.dialect.name == "sqlite":
                s.execute(text("BEGIN IMMEDIATE"))
            else:
                s.execute(text("SELECT pg_advisory_xact_lock(727401)"))
            for name, room in self._room(s, category).items():
                if estimate > room + 1e-9:
                    raise BudgetExceeded(f"Anggaran {name} tersisa ${max(room, 0):.3f}, butuh ${estimate:.3f}")
            e = LedgerEntry(created_at=self.clock.now(), category=category, provider=provider, note=note,
                            content_id=content_id, amount=estimate, estimate=estimate, status="reserved")
            s.add(e)
            s.flush()
            return e.id

    def settle(self, entry_id: int, actual: float | None = None) -> None:
        with self.db.session() as s:
            e = s.get(LedgerEntry, entry_id)
            e.status = "settled"
            if actual is not None:
                e.amount = actual

    def release(self, entry_id: int) -> None:
        """Hanya bila yakin provider tidak menagih."""
        with self.db.session() as s:
            e = s.get(LedgerEntry, entry_id)
            if e.status == "reserved":
                e.status = "released"

    def summary(self) -> dict:
        with self.db.session() as s:
            day, week = self._day_start(), self.clock.now() - timedelta(days=7)
            return {
                "hari_ini": round(self._spent(s, day), 4), "batas_harian": self.cfg.daily_limit,
                "bulan_ini": round(self._spent(s, day.replace(day=1)), 4), "batas_bulanan": self.cfg.monthly_limit,
                "7_hari": round(self._spent(s, week), 4),
                "hari_ini_per_kategori": {c: round(self._spent(s, day, c), 4) for c in ("llm", "image", "video")},
            }
