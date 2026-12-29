from __future__ import annotations

import re

from ..agent.config import PlatformConfig, QualityConfig


def compose(body: str, hashtags: list[str], p: PlatformConfig, q: QualityConfig) -> str:
    """Rakit caption akhir. Keterangan AI selalu ada dan tidak pernah terpotong."""
    body = re.sub(r"#\w+", "", body.replace(q.disclosure.text, "")).strip()
    tags = list(q.disclosure.hashtags)
    for t in hashtags:
        t = "#" + re.sub(r"\W", "", t)
        if len(t) > 1 and t.lower() not in {x.lower() for x in tags}:
            tags.append(t)
    tail = f"\n\n{q.disclosure.text}\n{' '.join(tags[:max(p.hashtag_limit, len(q.disclosure.hashtags))])}".rstrip()
    room = p.caption_limit - _utf16(tail)
    if _utf16(body) > room:
        while _utf16(body) > room - 1:
            body = body[:-1]
        body = body.rsplit(" ", 1)[0] + "…"
    return body + tail


def _utf16(s: str) -> int:
    return len(s.encode("utf-16-le")) // 2


def check(text: str, p: PlatformConfig, q: QualityConfig) -> list[str]:
    issues = []
    if q.disclosure.text not in text:
        issues.append("keterangan persona AI hilang")
    if _utf16(text) > p.caption_limit:
        issues.append("caption terlalu panjang")
    if len(re.findall(r"#\w+", text)) > max(p.hashtag_limit, len(q.disclosure.hashtags)):
        issues.append("hashtag terlalu banyak")
    if not text.split(q.disclosure.text)[0].strip():
        issues.append("caption kosong")
    issues += [f"frasa terlarang: {b}" for b in q.banned_phrases if b.lower() in text.lower()]
    return issues
