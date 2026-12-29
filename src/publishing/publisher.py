"""Penerbitan sekali-tepat. Prinsip: lebih baik tidak terbit daripada terbit dua kali atau mengaku terbit."""
from __future__ import annotations

from datetime import timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select, update

from ..agent.errors import InfluencerError, KillSwitchActive, NotConfigured, OutcomeUnknown, ProviderError
from ..database.models import Content, Idea, Post
from ..monitoring.log import event, redact
from ..providers.base import PostResult, PublishRequest
from . import captions

TERMINAL = {"published", "failed", "awaiting_human"}


class Publisher:
    def __init__(self, app):
        self.app = app

    def _save(self, post_id: int, **values) -> None:
        with self.app.db.session() as s:
            p = s.get(Post, post_id)
            for k, v in values.items():
                setattr(p, k, v)

    def _apply(self, post: Post, r: PostResult) -> None:
        values: dict = {"status": r.status, "error": r.detail}
        if r.remote_id:
            values["remote_id"] = r.remote_id
        if r.url:
            values["url"] = r.url
        if r.status == "published" and not post.published_at:
            values["published_at"] = self.app.clock.now()
        self._save(post.id, **values)
        self.app.memory.audit("publish." + r.status, post_id=post.id, platform=post.platform, remote_id=r.remote_id, url=r.url, detail=r.detail)
        event("publish." + r.status, post_id=post.id, platform=post.platform, url=r.url)
        self._roll_up(post.content_id)

    def _roll_up(self, content_id: int) -> None:
        with self.app.db.session() as s:
            st = set(s.scalars(select(Post.status).where(Post.content_id == content_id)))
            if st <= TERMINAL:
                s.get(Content, content_id).status = "published" if "published" in st else "awaiting_human" if "awaiting_human" in st else "failed"

    def gate(self) -> None:
        self.app.kill.ensure_running()
        if self.app.settings.mode == "live" and not self.app.settings.agent.autonomy.publishing_enabled:
            raise NotConfigured("autonomy.publishing_enabled masih false: pemilik belum mengizinkan publikasi otomatis")

    def _published_today(self, platform: str) -> int:
        tz = ZoneInfo(self.app.settings.agent.timezone)
        start = self.app.clock.now().astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
        with self.app.db.session() as s:
            return len(s.scalars(select(Post.id).where(Post.platform == platform, Post.published_at >= start)).all())

    def reconcile(self) -> dict:
        """Cocokkan status post yang menggantung. Dipanggil saat memegang lease, jadi `publishing` = proses lama mati."""
        now, out = self.app.clock.now(), {}
        with self.app.db.session() as s:
            rows = s.scalars(select(Post).where(Post.status.in_(["publishing", "processing", "unknown", "awaiting_human"]) |
                                                ((Post.status == "published") & Post.remote_id.is_(None)))).all()
        for p in rows:
            if p.platform not in self.app.social or now - p.due_at > timedelta(days=7):
                continue
            if not p.handle:
                if p.status == "publishing":   # belum menyentuh langkah tak terbatalkan
                    self._save(p.id, status="scheduled", error="proses terputus sebelum terbit; dijadwalkan ulang")
                    out[p.id] = "scheduled"
                continue
            try:
                r = self.app.social[p.platform].get_post_status(p.handle, self._caption(p))
            except InfluencerError as e:
                if p.status == "publishing":
                    self._save(p.id, status="unknown", error=redact(str(e)))
                event("publish.reconcile_error", post_id=p.id, error=str(e))
                continue
            if r.status != p.status or (r.remote_id and not p.remote_id):
                self._apply(p, r)
                out[p.id] = r.status
        return out

    def _caption(self, p: Post) -> str:
        with self.app.db.session() as s:
            return (s.get(Content, p.content_id).captions or {}).get(p.platform, "")

    def publish_due(self) -> dict:
        now, out = self.app.clock.now(), {}
        with self.app.db.session() as s:
            due = s.scalars(select(Post).where(Post.status == "scheduled", Post.due_at <= now).order_by(Post.due_at)).all()
        if due:
            self.gate()
        for p in due:
            self.app.kill.ensure_running()
            cfg = self.app.settings.enabled_platforms().get(p.platform)
            if cfg is None:
                self._save(p.id, status="failed", error="platform dinonaktifkan")
                self._roll_up(p.content_id)
                continue
            if self._published_today(p.platform) >= cfg.max_posts_per_day:
                self._save(p.id, due_at=now + timedelta(hours=6), error="batas harian platform tercapai")
                continue
            out[p.id] = self._publish_one(p, cfg)
        return out

    def _publish_one(self, p: Post, cfg) -> str:
        app = self.app
        with app.db.session() as s:   # klaim atomik
            claimed = s.execute(update(Post).where(Post.id == p.id, Post.status == "scheduled")
                                .values(status="publishing", attempts=Post.attempts + 1)).rowcount
            c = s.get(Content, p.content_id)
            title = s.get(Idea, c.idea_id).title
        if not claimed:
            return "skipped"
        provider, caption = app.social[p.platform], (c.captions or {}).get(p.platform, "")
        files = [app.settings.root / m for m in c.media]
        try:
            if missing := [f.name for f in files if not f.exists()]:
                raise ProviderError(f"aset hilang: {missing}")
            if not files or (bad := captions.check(caption, cfg, app.settings.quality)):
                raise ProviderError(f"gagal pemeriksaan akhir: {bad if files else 'tanpa aset'}")
            urls = app.assets.expose(files) if c.format in provider.needs_public_url else []
            req = PublishRequest(c.format, caption, files, urls, title, {"pillar": c.pillar})

            def mark(handle: str) -> None:
                app.kill.ensure_running()   # kesempatan terakhir sebelum terbit
                self._save(p.id, handle=handle)

            app.memory.audit("publish.attempt", post_id=p.id, platform=p.platform, format=c.format)
            result = provider.publish_video(req, mark) if c.format == "reel" else provider.publish_post(req, mark)
        except KillSwitchActive:
            with app.db.session() as s:
                row = s.get(Post, p.id)
                row.status = "unknown" if row.handle else "scheduled"
            raise
        except OutcomeUnknown as e:
            result = PostResult("unknown", detail=redact(str(e)))
        except Exception as e:
            result = self._after_error(p, e)
            if result is None:
                return "retry"
        self._apply(p, result)
        return result.status

    def _after_error(self, p: Post, e: Exception) -> PostResult | None:
        detail = redact(f"{type(e).__name__}: {e}")
        with self.app.db.session() as s:
            row = s.get(Post, p.id)
            if row.handle and not getattr(e, "rejected", False):
                return PostResult("unknown", detail=detail)     # mungkin sudah terbit: cocokkan dulu, jangan ulang
            soft = isinstance(e, NotConfigured) or (isinstance(e, ProviderError) and e.retryable)
            if soft and row.attempts <= self.app.settings.budget.retry_limit:
                row.status, row.handle, row.error = "scheduled", None, detail
                row.due_at = self.app.clock.now() + timedelta(minutes=15 * 2 ** row.attempts)
                event("publish.retry_later", post_id=p.id, error=detail)
                return None
        return PostResult("failed", detail=detail)
