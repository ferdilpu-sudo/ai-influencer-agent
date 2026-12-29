from __future__ import annotations

from ..agent.errors import NotConfigured, ProviderError
from ..agent.schemas import ResearchOut
from ..database.models import ResearchReport
from ..monitoring.log import event


def run(app) -> dict:
    """SKILL 01. Kumpulkan bahan lewat provider, lalu ringkas menjadi laporan terstruktur."""
    cfg, errors = app.settings.agent.research, []
    for p in app.research:
        try:
            half = max(1, cfg.max_searches // 2)
            trends = p.search_trends(app.identity.niche, half)
            rivals = p.search_competitors(cfg.competitors, app.identity.niche, half)
            break
        except (ProviderError, NotConfigured) as e:
            errors.append(f"{p.key}: {e}")
            event("research.provider_failed", provider=p.key, error=str(e))
    else:
        raise ProviderError("Semua provider riset gagal: " + " | ".join(errors))
    known = {*trends["sources"], *rivals["sources"]}
    out = app.llm.ask("research", "Ubah catatan riset menjadi laporan terstruktur. Hanya gunakan fakta di catatan dan URL dari daftar sumber.",
                      {"today": app.clock.now().date(), "trend_notes": trends["notes"], "competitor_notes": rivals["notes"],
                       "sources": sorted(known), "own_performance": app.memory.get("performance", "summary")}, ResearchOut)
    data = out.model_dump()
    for t in data["trends"]:
        if t["source_url"] not in known:    # URL karangan dibuang
            t["source_url"] = ""
    data["sources"] = sorted(known)
    with app.db.session() as s:
        s.add(ResearchReport(created_at=app.clock.now(), provider=p.key, data=data))
    app.memory.put("strategic", "audience_insights", {"items": data["audience_insights"]})
    return {"trends": len(data["trends"]), "sources": len(known)}
