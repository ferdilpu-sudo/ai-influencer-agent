"""Akses memori jangka panjang. Kategori: identity, strategic, creative, performance, operational, system."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import desc, func, select

from ..database.models import AuditLog, Decision, MemoryItem
from ..database.session import Database

CATEGORIES = {"identity", "strategic", "creative", "performance", "operational", "system"}


class MemoryStore:
    def __init__(self, db: Database, clock):
        self.db, self.clock = db, clock

    def put(self, category: str, key: str, value: dict[str, Any]) -> int:
        if category not in CATEGORIES:
            raise ValueError(f"kategori memori tidak dikenal: {category}")
        with self.db.session() as s:
            v = (s.scalar(select(func.max(MemoryItem.version)).where(
                MemoryItem.category == category, MemoryItem.key == key)) or 0) + 1
            s.add(MemoryItem(category=category, key=key, version=v, value=value, created_at=self.clock.now()))
            return v

    def _latest(self, category: str, key: str) -> MemoryItem | None:
        with self.db.session() as s:
            return s.scalar(select(MemoryItem).where(MemoryItem.category == category, MemoryItem.key == key)
                            .order_by(desc(MemoryItem.version)).limit(1))

    def get(self, category: str, key: str, default: Any = None) -> Any:
        row = self._latest(category, key)
        return row.value if row else default

    def written_at(self, category: str, key: str) -> datetime | None:
        row = self._latest(category, key)
        return row.created_at if row else None

    def set_state(self, key: str, value: dict[str, Any]) -> None:
        """Status operasional yang sering berubah: ditimpa, tanpa histori versi."""
        with self.db.session() as s:
            row = s.scalar(select(MemoryItem).where(MemoryItem.category == "operational", MemoryItem.key == key))
            if row:
                row.value, row.created_at = value, self.clock.now()
            else:
                s.add(MemoryItem(category="operational", key=key, version=1, value=value, created_at=self.clock.now()))

    def decide(self, kind: str, choice: str, reason: str, **inputs: Any) -> None:
        with self.db.session() as s:
            s.add(Decision(created_at=self.clock.now(), kind=kind, choice=choice, reason=reason, inputs=inputs))

    def audit(self, action: str, **detail: Any) -> None:
        with self.db.session() as s:
            s.add(AuditLog(created_at=self.clock.now(), action=action, detail=detail))
