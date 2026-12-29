from __future__ import annotations

from sqlalchemy import func, select

from ..agent.errors import ProviderError
from ..agent.schemas import BriefOut
from ..database.models import Asset, Content, Experiment, Idea


def shot_count(app, fmt: str) -> int:
    p = app.settings.agent.production
    return {"image": 1, "carousel": p.carousel_slides, "reel": p.reel_shots}[fmt]


def _experiment(app, content: Content) -> tuple[int | None, str | None, str]:
    with app.db.session() as s:
        e = s.scalar(select(Experiment).where(Experiment.status == "running").order_by(Experiment.id.desc()))
        if not e:
            return None, None, ""
        n = dict(s.execute(select(Content.arm, func.count()).where(Content.experiment_id == e.id, Content.status != "cancelled").group_by(Content.arm)).all())
        arm = "a" if n.get("a", 0) <= n.get("b", 0) else "b"
        return e.id, arm, e.arm_a if arm == "a" else e.arm_b


def run(app, content_id: int) -> None:
    """SKILL 04. Ide -> brief dan shot list."""
    with app.db.session() as s:
        c = s.get(Content, content_id)
        idea = s.get(Idea, c.idea_id)
        lessons = [q for q in s.scalars(select(Asset.qc).where(Asset.status == "rejected").order_by(Asset.id.desc()).limit(6))]
    if c.brief:
        return
    exp_id, arm, instruction = _experiment(app, c)
    n = shot_count(app, c.format)
    brief = app.llm.ask("creative-director", f"Buat brief dengan tepat {n} shot.", {
        "idea": {"title": idea.title, "hook": idea.hook, "angle": idea.angle, "pillar": idea.pillar, "trend": idea.trend},
        "format": c.format, "shot_count": n, "shot_seconds": app.settings.agent.production.shot_seconds,
        "experiment_instruction": instruction, "avoid_visual_problems": [i for q in lessons for i in q.get("issues", [])][:8]},
        BriefOut, content_id=content_id)
    if len(brief.shots) < n:
        raise ProviderError(f"brief hanya berisi {len(brief.shots)} dari {n} shot")
    data = brief.model_dump()
    data["shots"] = data["shots"][:n]
    with app.db.session() as s:
        c = s.get(Content, content_id)
        c.brief, c.experiment_id, c.arm, c.status = data, exp_id, arm, "briefed"
