from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from ..agent.errors import NotConfigured, ProviderError
from ..database.models import AccountSnapshot, MetricSnapshot, Post
from ..monitoring.log import event

MILESTONES = (1, 24, 48, 72, 168, 336, 720)   # jam setelah terbit


def due_milestone(age: float, last_age: float | None) -> bool:
    return any((last_age or 0) < m <= age for m in MILESTONES)


def run(app) -> dict:
    """Ambil metrik hanya saat melewati tonggak umur, agar hemat kuota API."""
    now, saved, failed = app.clock.now(), 0, 0
    with app.db.session() as s:
        posts = s.scalars(select(Post).where(Post.status == "published", Post.remote_id.is_not(None),
                                             Post.published_at >= now - timedelta(days=31))).all()
        last = dict(s.execute(select(MetricSnapshot.post_id, func.max(MetricSnapshot.age_hours)).group_by(MetricSnapshot.post_id)).all())
    for p in posts:
        age = (now - p.published_at).total_seconds() / 3600
        if p.platform not in app.social or not due_milestone(age, last.get(p.id)):
            continue
        app.kill.ensure_running()
        try:
            m = app.social[p.platform].get_analytics(p.remote_id)
        except (ProviderError, NotConfigured) as e:
            failed += 1
            event("analytics.failed", post_id=p.id, platform=p.platform, error=str(e))
            continue
        with app.db.session() as s:
            s.add(MetricSnapshot(post_id=p.id, captured_at=now, age_hours=age, **m.__dict__))
        saved += 1
    for name, provider in app.social.items():
        try:
            n = provider.get_followers()
        except (ProviderError, NotConfigured) as e:
            event("analytics.followers_failed", platform=name, error=str(e))
            continue
        if n is not None:
            with app.db.session() as s:
                s.add(AccountSnapshot(platform=name, captured_at=now, followers=n))
    return {"snapshots": saved, "failed": failed}
