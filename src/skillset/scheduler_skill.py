from __future__ import annotations

from sqlalchemy import select

from ..database.models import Content, Post
from ..providers.mock import rng_for
from ..publishing.scheduling import next_slot


def run(app, content_id: int) -> None:
    """Tentukan waktu tayang per platform dari jam yang dipelajari, dengan sebagian eksplorasi."""
    cfg = app.settings.agent
    learned = app.memory.get("strategic", "posting_hours", {})
    with app.db.session() as s:
        c = s.get(Content, content_id)
        for name in c.captions:
            if s.scalar(select(Post.id).where(Post.content_id == content_id, Post.platform == name)):
                continue
            p = app.settings.platforms[name]
            taken = list(s.scalars(select(Post.due_at).where(Post.platform == name, Post.status != "failed")))
            r = rng_for("jam", content_id, name)
            explore = r.randrange(8, 22) if r.random() < cfg.learning.exploration else None
            due = next_slot(app.clock.now(), cfg.timezone, learned.get(name) or p.posting_hours, taken,
                            min(app.posts_per_day(), p.max_posts_per_day), explore)
            s.add(Post(content_id=content_id, platform=name, status="scheduled", due_at=due))
        c.status = "scheduled"
