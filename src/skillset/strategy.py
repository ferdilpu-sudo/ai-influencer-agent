from __future__ import annotations

from sqlalchemy import select

from ..agent.schemas import StrategyOut
from ..database.models import Experiment


def run(app) -> dict:
    """SKILL 02. Pilar berasal dari identitas manusia; LLM hanya mengisi arah dan eksperimen."""
    out = app.llm.ask("strategy", "Susun strategi satu minggu ke depan.", {
        "pillars": app.identity.pillars, "research": app.latest_research(), "performance": app.memory.get("performance", "summary"),
        "learning": app.memory.get("performance", "learning"), "pillar_weights": app.pillar_weights(),
        "experiment_results": app.memory.get("creative", "experiment_results"), "previous": app.memory.get("strategic", "strategy")}, StrategyOut)
    data = out.model_dump()
    data["pillars"] = [p for p in data["pillars"] if p["name"] in app.identity.pillars]
    app.memory.put("strategic", "strategy", data)
    with app.db.session() as s:
        running = s.scalar(select(Experiment.id).where(Experiment.status == "running"))
        if not running and out.experiments:
            s.add(Experiment(created_at=app.clock.now(), **out.experiments[0].model_dump(), status="running", result={}))
            app.memory.decide("experiment", out.experiments[0].variable, out.experiments[0].hypothesis)
    return {"summary": out.summary, "experiments": len(out.experiments)}
