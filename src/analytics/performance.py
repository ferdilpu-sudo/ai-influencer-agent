from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass
from statistics import fmean

from sqlalchemy import select

from ..database.models import Content, Idea, MetricSnapshot, Post
from ..decision_engine.learning import percentile_ranks


@dataclass
class Result:
    content_id: int
    platform: str
    pillar: str
    format: str
    title: str
    hook: str
    hour: int
    published_at: object
    scores: dict
    experiment_id: int | None
    arm: str | None
    views: int
    engagement_rate: float
    outcome: float = 0.0      # 0-1, peringkat relatif di dalam platform


def results(app) -> list[Result]:
    """Satu baris per post matang. Dibandingkan pada umur setara: snapshot pertama setelah maturity_hours."""
    from zoneinfo import ZoneInfo
    tz, out = ZoneInfo(app.settings.agent.timezone), []
    with app.db.session() as s:
        rows = s.execute(select(Post, Content, Idea, MetricSnapshot).join(Content, Post.content_id == Content.id)
                         .join(Idea, Content.idea_id == Idea.id).join(MetricSnapshot, MetricSnapshot.post_id == Post.id)
                         .where(MetricSnapshot.age_hours >= app.settings.agent.learning.maturity_hours)
                         .order_by(MetricSnapshot.age_hours)).all()
    seen = set()
    for p, c, i, m in rows:
        base = m.views if m.views is not None else m.reach
        if p.id in seen or base is None:
            continue
        seen.add(p.id)
        g = lambda x: x or 0
        er = (g(m.likes) + 2 * g(m.comments) + 3 * g(m.shares) + 3 * g(m.saves)) / max(base, 1)
        out.append(Result(c.id, p.platform, c.pillar, c.format, i.title, i.hook, p.published_at.astimezone(tz).hour, p.published_at,
                          i.scores, c.experiment_id, c.arm, base, er))
    groups = defaultdict(list)
    for r in out:
        groups[r.platform].append(r)
    for g_ in groups.values():
        a, b = percentile_ranks([r.engagement_rate for r in g_]), percentile_ranks([math.log1p(r.views) for r in g_])
        for r, x, y in zip(g_, a, b):
            r.outcome = 0.5 * x + 0.5 * y
    return out


def by_content(rs: list[Result]) -> dict[int, tuple[Result, float]]:
    d = defaultdict(list)
    for r in rs:
        d[r.content_id].append(r)
    return {k: (v[0], fmean(x.outcome for x in v)) for k, v in d.items()}
