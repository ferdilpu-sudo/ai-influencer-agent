from __future__ import annotations

from pathlib import Path

from sqlalchemy import select

from ..agent.errors import QualityRejected
from ..agent.schemas import VisualQCOut
from ..database.models import Asset
from ..monitoring.log import event
from ..providers.base import ImageRequest
from ..publishing import media


def prompt(app, shot: dict, aspect: str) -> str:
    return (f"Candid smartphone photo, {aspect} vertical. The person must be EXACTLY the same individual as in the reference images: "
            f"{app.identity.visual_prompt}. Same facial structure, skin tone, hair and body proportions.\n"
            f"Scene: {shot['scene']}\nPose and expression: {shot['pose_expression']}\nOutfit: {shot['outfit']}\n"
            f"Location: {shot['location']}\nLighting: {shot['lighting']}\nCamera: {shot['camera']}\n"
            "Natural skin texture with pores, realistic hands with five fingers, slightly imperfect everyday framing. "
            "No text, captions, logos, watermarks, or recognizable real people.")


def verdict(app, kind_skill: str, files: list[Path], shot: dict, content_id: int) -> tuple[bool, dict]:
    refs = app.identity.references[:3]
    out = app.llm.ask(kind_skill, "Periksa mutu kandidat terhadap referensi dan brief.",
                      {"reference_count": len(refs), "brief_shot": shot}, VisualQCOut, images=[*refs, *files], content_id=content_id)
    data = out.model_dump()
    low = {k: data[k] for k, m in app.settings.quality.visual.items() if data[k] < m}
    data["failed"] = low
    return not low, data


def _mark(app, asset_id: int, status: str, qc: dict) -> None:
    with app.db.session() as s:
        a = s.get(Asset, asset_id)
        a.status, a.qc = status, qc


def existing(app, content_id: int, slot: str, status: str) -> Asset | None:
    with app.db.session() as s:
        return s.scalar(select(Asset).where(Asset.content_id == content_id, Asset.slot == slot, Asset.status == status).order_by(Asset.id.desc()))


def rejected(app, content_id: int, slot: str) -> list[Asset]:
    with app.db.session() as s:
        return list(s.scalars(select(Asset).where(Asset.content_id == content_id, Asset.slot == slot, Asset.status == "rejected").order_by(Asset.id)))


def produce(app, content_id: int, slot: str, shot: dict, aspect: str, anchor: Path | None = None) -> Path:
    """SKILL 05. Hasilkan -> periksa -> perbaiki, dengan jumlah percobaan terbatas (dihitung lintas proses)."""
    limit = app.settings.budget.retry_limit + 1
    while True:
        if done := existing(app, content_id, slot, "approved"):
            return Path(done.path)
        asset = existing(app, content_id, slot, "ready")      # sudah dibayar tetapi belum diperiksa
        if asset is None:
            bad = rejected(app, content_id, slot)
            if len(bad) >= limit:
                raise QualityRejected(f"{slot}: {len(bad)} gambar gagal QC, terakhir: {bad[-1].qc.get('issues')}")
            text = prompt(app, shot, aspect)
            if bad and (fix := bad[-1].qc.get("fix_instructions")):
                text += f"\nCorrections from the previous attempt: {fix}"
            refs = [*app.identity.references[:4], *([anchor] if anchor else [])]
            asset = app.router.generate("image", ImageRequest(text, aspect, refs), content_id, slot)
        path = Path(asset.path)
        if issues := media.check_image(path, app.settings.quality, aspect):
            ok, qc = False, {"issues": issues, "fix_instructions": ""}
        else:
            ok, qc = verdict(app, "image-producer", [path], shot, content_id)
        _mark(app, asset.id, "approved" if ok else "rejected", qc)
        event("qc.image", content_id=content_id, slot=slot, ok=ok, failed=qc.get("failed"), issues=qc["issues"])
