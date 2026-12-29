from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import TypeDecorator


class UTC(TypeDecorator):
    """Selalu aware-UTC di Python, di SQLite maupun PostgreSQL."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("datetime naive ditolak")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    type_annotation_map = {dict[str, Any]: JSON, list[Any]: JSON, datetime: UTC}


class MemoryItem(Base):
    """Memori berversi: tulis = versi baru, histori tidak hilang."""
    __tablename__ = "memory_items"
    __table_args__ = (UniqueConstraint("category", "key", "version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    category: Mapped[str] = mapped_column(String(32), index=True)
    key: Mapped[str] = mapped_column(String(128), index=True)
    version: Mapped[int]
    value: Mapped[dict[str, Any]]
    created_at: Mapped[datetime]


class ResearchReport(Base):
    __tablename__ = "research_reports"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(index=True)
    provider: Mapped[str] = mapped_column(String(64))
    data: Mapped[dict[str, Any]]


class Idea(Base):
    __tablename__ = "ideas"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(index=True)
    title: Mapped[str] = mapped_column(Text)
    hook: Mapped[str] = mapped_column(Text)
    angle: Mapped[str] = mapped_column(Text)
    pillar: Mapped[str] = mapped_column(String(128))
    format: Mapped[str] = mapped_column(String(16))
    trend: Mapped[str] = mapped_column(Text, default="")
    scores: Mapped[dict[str, Any]]
    total: Mapped[float] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(16), index=True)  # selected | reserve | rejected
    reason: Mapped[str] = mapped_column(Text, default="")


class Content(Base):
    """planned -> briefed -> produced -> approved -> scheduled -> published | cancelled"""
    __tablename__ = "contents"
    id: Mapped[int] = mapped_column(primary_key=True)
    idea_id: Mapped[int] = mapped_column(ForeignKey("ideas.id"))
    created_at: Mapped[datetime]
    status: Mapped[str] = mapped_column(String(16), index=True)
    pillar: Mapped[str] = mapped_column(String(128))
    format: Mapped[str] = mapped_column(String(16))
    brief: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    captions: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    media: Mapped[list[Any]] = mapped_column(JSON, default=list)
    qc: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    experiment_id: Mapped[int | None] = mapped_column(ForeignKey("experiments.id"), nullable=True)
    arm: Mapped[str | None] = mapped_column(String(1), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str] = mapped_column(Text, default="")


class Asset(Base):
    """pending -> ready -> approved | rejected | failed. `job_id` membuat polling bisa dilanjutkan."""
    __tablename__ = "assets"
    id: Mapped[int] = mapped_column(primary_key=True)
    content_id: Mapped[int] = mapped_column(ForeignKey("contents.id"), index=True)
    created_at: Mapped[datetime]
    slot: Mapped[str] = mapped_column(String(32))
    kind: Mapped[str] = mapped_column(String(8))
    provider: Mapped[str] = mapped_column(String(64))
    prompt: Mapped[str] = mapped_column(Text)
    job_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    ledger_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    path: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    qc: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


class Post(Base):
    """scheduled -> publishing -> published | awaiting_human | processing | unknown | failed"""
    __tablename__ = "posts"
    __table_args__ = (UniqueConstraint("content_id", "platform"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    content_id: Mapped[int] = mapped_column(ForeignKey("contents.id"), index=True)
    platform: Mapped[str] = mapped_column(String(16), index=True)
    status: Mapped[str] = mapped_column(String(16), index=True)
    due_at: Mapped[datetime] = mapped_column(index=True)
    handle: Mapped[str | None] = mapped_column(Text, nullable=True)
    remote_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(UTC, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[str] = mapped_column(Text, default="")


class MetricSnapshot(Base):
    """NULL berarti platform tidak menyediakan metrik itu, bukan nol."""
    __tablename__ = "metric_snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    post_id: Mapped[int] = mapped_column(ForeignKey("posts.id"), index=True)
    captured_at: Mapped[datetime]
    age_hours: Mapped[float]
    views: Mapped[int | None]
    reach: Mapped[int | None]
    likes: Mapped[int | None]
    comments: Mapped[int | None]
    shares: Mapped[int | None]
    saves: Mapped[int | None]
    avg_watch_seconds: Mapped[float | None]
    raw: Mapped[dict[str, Any]]


class AccountSnapshot(Base):
    __tablename__ = "account_snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(16), index=True)
    captured_at: Mapped[datetime]
    followers: Mapped[int]


class LedgerEntry(Base):
    """reserved -> settled | released. Reservasi ikut dihitung sebagai pengeluaran."""
    __tablename__ = "ledger"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(index=True)
    category: Mapped[str] = mapped_column(String(16), index=True)
    provider: Mapped[str] = mapped_column(String(64))
    note: Mapped[str] = mapped_column(Text, default="")
    content_id: Mapped[int | None]
    amount: Mapped[float]
    estimate: Mapped[float]
    status: Mapped[str] = mapped_column(String(16))


class Decision(Base):
    __tablename__ = "decisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(index=True)
    kind: Mapped[str] = mapped_column(String(64), index=True)
    choice: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    inputs: Mapped[dict[str, Any]]


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime]
    action: Mapped[str] = mapped_column(String(64), index=True)
    detail: Mapped[dict[str, Any]]


class Experiment(Base):
    __tablename__ = "experiments"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime]
    variable: Mapped[str] = mapped_column(Text)
    arm_a: Mapped[str] = mapped_column(Text)
    arm_b: Mapped[str] = mapped_column(Text)
    hypothesis: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(16), index=True)  # running | concluded
    result: Mapped[dict[str, Any]]


class WorkflowRun(Base):
    __tablename__ = "workflow_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    workflow: Mapped[str] = mapped_column(String(64), index=True)
    started_at: Mapped[datetime]
    finished_at: Mapped[datetime | None] = mapped_column(UTC, nullable=True)
    status: Mapped[str] = mapped_column(String(16))
    steps: Mapped[list[Any]] = mapped_column(JSON, default=list)


class Lease(Base):
    __tablename__ = "leases"
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    holder: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime]
