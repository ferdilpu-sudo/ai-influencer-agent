"""SKILL 07 (bagian teks): caption per platform dan content QC."""
from __future__ import annotations

from ..agent.errors import QualityRejected
from ..agent.schemas import CaptionsOut, ContentQCOut
from ..database.models import Content
from ..publishing import captions


def run(app, content_id: int) -> None:
    with app.db.session() as s:
        c = s.get(Content, content_id)
    if c.captions:
        return
    q = app.settings.quality
    plats = {n: p for n, p in app.settings.enabled_platforms().items() if c.format in p.formats}
    if not plats:
        raise QualityRejected(f"tidak ada platform aktif untuk format {c.format}")
    feedback: list[str] = []
    for _ in range(app.settings.budget.retry_limit + 1):
        out = app.llm.ask("publisher", "MENULIS caption untuk setiap platform.", {
            "platforms": sorted(plats), "hook": c.brief["hook"], "concept": c.brief["concept"], "story": c.brief["story"], "format": c.format,
            "hashtag_limit": {n: p.hashtag_limit for n, p in plats.items()}, "suggested_hashtags": (app.latest_research() or {}).get("hashtags", []),
            "fix_these_problems": feedback}, CaptionsOut, content_id=content_id)
        final = {x.platform: captions.compose(x.caption, x.hashtags, plats[x.platform], q) for x in out.captions if x.platform in plats}
        feedback = [f"{n}: caption tidak dibuat" for n in plats if n not in final]
        feedback += [f"{n}: {i}" for n, t in final.items() for i in captions.check(t, plats[n], q)]
        if feedback:
            continue
        qc = app.llm.ask("publisher", "MEMERIKSA konten sebelum terbit.", {"brief": c.brief, "captions": final}, ContentQCOut, content_id=content_id)
        data = qc.model_dump()
        low = [f"{k} {data[k]:.1f} < {m}" for k, m in q.content.items() if data[k] < m]
        if not low and not qc.unsafe:
            with app.db.session() as s:
                row = s.get(Content, content_id)
                row.captions, row.qc, row.status = final, data, "approved"
            return
        feedback = low + qc.issues + (["ditandai tidak aman"] if qc.unsafe else [])
    raise QualityRejected(f"caption/konten gagal QC: {feedback}")
