from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from statistics import fmean

from sqlalchemy import select

from ..agent.schemas import LearningOut
from ..analytics.performance import by_content, results
from ..database.models import AccountSnapshot


def run(app) -> dict:
    """SKILL 08. Angka dihitung oleh kode; LLM hanya menafsirkan."""
    rs = results(app)
    if not rs:
        return {"mature_posts": 0}
    def table(key):
        d = defaultdict(list)
        for r in rs:
            d[key(r)].append(r)
        return {str(k): {"n": len(v), "outcome": round(fmean(x.outcome for x in v), 3), "er": round(fmean(x.engagement_rate for x in v), 4),
                         "views": round(fmean(x.views for x in v))} for k, v in d.items()}
    growth = {}
    with app.db.session() as s:
        for name in app.social:
            snaps = s.scalars(select(AccountSnapshot).where(AccountSnapshot.platform == name, AccountSnapshot.captured_at >= app.clock.now() - timedelta(days=8))
                              .order_by(AccountSnapshot.captured_at)).all()
            if len(snaps) > 1:
                growth[name] = snaps[-1].followers - snaps[0].followers
    ranked = sorted(by_content(rs).values(), key=lambda x: -x[1])
    brief = lambda xs: [{"title": r.title, "hook": r.hook, "pillar": r.pillar, "format": r.format, "outcome": round(o, 3)} for r, o in xs]
    summary = {"mature_posts": len(rs), "by_pillar": table(lambda r: r.pillar), "by_format": table(lambda r: r.format),
               "by_platform": table(lambda r: r.platform), "by_hour": table(lambda r: r.hour), "follower_growth_7d": growth,
               "top": brief(ranked[:5]), "bottom": brief(ranked[-5:]) if len(ranked) > 5 else []}
    previous = app.memory.get("performance", "summary")
    app.memory.put("performance", "summary", summary)
    if previous and previous["mature_posts"] == len(rs):
        return {"mature_posts": len(rs), "learning": "tidak ada data baru"}   # hemat biaya LLM
    out = app.llm.ask("analyst", "Tafsirkan performa ini.", {"summary": summary, "previous_learning": app.memory.get("performance", "learning")}, LearningOut)
    app.memory.put("performance", "learning", out.model_dump())
    return {"mature_posts": len(rs), "learning": out.summary}
