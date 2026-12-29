from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from ..agent.schemas import IdeaScoresOut, IdeasOut
from ..database.models import Content, Idea
from ..decision_engine.scoring import Candidate, blend_history, select as choose
from . import personality


def run(app, count: int) -> dict:
    """Ide -> skor kritikus -> skor karakter -> data nyata -> seleksi."""
    cfg = app.settings.agent
    since = app.clock.now() - timedelta(days=60)
    with app.db.session() as s:
        recent = list(s.scalars(select(Idea.title).where(Idea.created_at >= since, Idea.status == "selected").order_by(Idea.id.desc()).limit(80)))
    formats = [f for f in cfg.production.formats if any(f in p.formats for p in app.settings.enabled_platforms().values())]
    pillar_w, format_w = app.pillar_weights(), app.memory.get("strategic", "format_weights", {})
    drafts = app.llm.ask("ideation", "MEMBUAT ide konten baru.", {
        "count": cfg.production.ideas_per_cycle, "pillars": app.identity.pillars, "pillar_weights": pillar_w, "formats": formats,
        "format_weights": format_w, "research": app.latest_research(), "strategy": app.memory.get("strategic", "strategy"),
        "learning": app.memory.get("performance", "learning"), "recent_titles": recent[:40]}, IdeasOut).ideas
    drafts = [d for d in drafts if d.pillar in app.identity.pillars and d.format in formats]
    if not drafts:
        app.memory.set_state("last_selection", {"accepted": 0})
        return {"generated": 0, "selected": 0}

    payload = [{"index": i, **d.model_dump()} for i, d in enumerate(drafts)]
    critic = {x.index: x for x in app.llm.ask("ideation", "MENILAI ide-ide ini.", {
        "ideas": payload, "research": app.latest_research()}, IdeaScoresOut).scores}
    brand = personality.review(app, payload)
    history = app.memory.get("performance", "history", {})   # {"pilar|format": {"mean","n"}}

    cands = []
    for i, d in enumerate(drafts):
        if i not in critic or i not in brand:   # penilai melewatkan ide ini: jangan menebak
            continue
        c, h = critic[i], history.get(f"{d.pillar}|{d.format}", {"mean": 0.5, "n": 0})
        cands.append(Candidate(d.title, d.hook, d.angle, d.pillar, d.format, d.trend, {
            "audience_relevance": c.audience_relevance, "brand_consistency": brand[i][0],
            "engagement_potential": blend_history(c.engagement_potential, h["mean"], h["n"]),
            "creative_originality": c.creative_originality, "trend_relevance": c.trend_relevance,
            "production_feasibility": app.feasibility(d.format)}, veto=brand[i][1]))
    choose(cands, cfg.decision, app.scoring_weights(), pillar_w, recent, count)

    picked = 0
    with app.db.session() as s:
        for c in cands:
            row = Idea(created_at=app.clock.now(), title=c.title, hook=c.hook, angle=c.angle, pillar=c.pillar, format=c.format,
                       trend=c.trend, scores=c.scores, total=c.total, status=c.status, reason=c.reason)
            s.add(row)
            s.flush()
            if c.status == "selected":
                picked += 1
                s.add(Content(idea_id=row.id, created_at=app.clock.now(), status="planned", pillar=c.pillar, format=c.format, media=[], qc={}))
    app.memory.set_state("last_selection", {"accepted": picked})
    for c in cands:
        app.memory.decide("idea", c.status, c.reason, title=c.title, total=c.total, scores=c.scores)
    return {"generated": len(drafts), "selected": picked}
