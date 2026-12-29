"""Menggabungkan SKILL 05 dan 06 untuk satu konten."""
from __future__ import annotations

from ..database.models import Content
from ..publishing import media
from . import image_producer, video_producer


def run(app, content_id: int) -> None:
    with app.db.session() as s:
        c = s.get(Content, content_id)
    if c.media:
        return
    shots, root = c.brief["shots"], app.settings.root
    if c.format == "reel":
        files = [video_producer.produce(app, content_id, shots)]
    else:
        files, anchor = [], None
        for i, shot in enumerate(shots):
            src = image_producer.produce(app, content_id, f"img{i}", shot, "4:5", anchor)
            anchor = anchor or src
            files.append(media.finalize_image(src, root / "storage" / "approved" / f"c{content_id}_{i}_{app.run_token}.jpg", "4:5"))
    with app.db.session() as s:
        c = s.get(Content, content_id)
        c.media, c.status = [str(f.relative_to(root)) for f in files], "produced"
