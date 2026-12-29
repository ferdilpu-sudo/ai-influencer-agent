from __future__ import annotations

from pathlib import Path

from ..agent.errors import QualityRejected
from ..monitoring.log import event
from ..providers.base import VideoRequest
from ..publishing import media
from . import image_producer as img


def prompt(shot: dict, fix: str = "") -> str:
    text = (f"Animate this photo as one continuous handheld smartphone shot. Motion: {shot['motion']}. Camera: {shot['camera']}. "
            f"Ambient sound only: {shot['audio']}. The person keeps exactly the same face, hair, outfit and body. "
            "Natural physics, no cuts, no morphing, no subtitles or on-screen text, no music, no speech.")
    return text + (f" Corrections from the previous attempt: {fix}" if fix else "")


def clip(app, content_id: int, i: int, shot: dict, keyframe: Path) -> Path:
    slot, limit = f"clip{i}", app.settings.budget.retry_limit + 1
    while True:
        if done := img.existing(app, content_id, slot, "approved"):
            return Path(done.path)
        asset = img.existing(app, content_id, slot, "ready")
        if asset is None:
            bad = img.rejected(app, content_id, slot)
            if len(bad) >= limit:
                raise QualityRejected(f"{slot}: {len(bad)} video gagal QC, terakhir: {bad[-1].qc.get('issues')}")
            fix = bad[-1].qc.get("fix_instructions", "") if bad else ""
            asset = app.router.generate("video", VideoRequest(prompt(shot, fix), app.settings.agent.production.shot_seconds, "9:16", keyframe), content_id, slot)
        path = Path(asset.path)
        if issues := media.check_video(path, app.settings.quality, final=False):
            ok, qc = False, {"issues": issues, "fix_instructions": ""}
        elif asset.provider == "local_motion":      # isinya foto yang sudah lolos QC
            ok, qc = True, {"issues": [], "note": "gerak kamera lokal"}
        else:
            ok, qc = img.verdict(app, "video-producer", media.frames(path, path.parent / "frames"), shot, content_id)
        img._mark(app, asset.id, "approved" if ok else "rejected", qc)
        event("qc.video", content_id=content_id, slot=slot, ok=ok, failed=qc.get("failed"), issues=qc["issues"])


def produce(app, content_id: int, shots: list[dict]) -> Path:
    """SKILL 06. Foto kunci per adegan -> animasi -> gabungkan -> periksa hasil akhir."""
    clips, anchor = [], None
    for i, shot in enumerate(shots):
        key = img.produce(app, content_id, f"key{i}", shot, "9:16", anchor)
        anchor = anchor or key
        clips.append(clip(app, content_id, i, shot, key))
    out = app.settings.root / "storage" / "approved" / f"c{content_id}_{app.run_token}.mp4"
    media.assemble(clips, out, app.settings.quality, "ultrafast" if app.settings.mode == "mock" else "medium")
    if issues := media.check_video(out, app.settings.quality, final=True):
        raise QualityRejected(f"video akhir gagal: {issues}")
    return out
