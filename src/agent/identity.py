from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .errors import NotConfigured
from .skills import split_frontmatter

FILES = ("character_profile", "personality", "visual_identity", "backstory", "brand_guidelines")
IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}


@dataclass(frozen=True)
class Identity:
    name: str
    age: int
    language: str
    niche: str
    approved: bool
    pillars: list[str]
    visual_prompt: str      # deskripsi fisik ringkas, disisipkan ke tiap prompt gambar
    document: str           # gabungan lima file, untuk LLM
    references: list[Path]


def load_identity(root: Path) -> Identity:
    parts, metas = [], {}
    for name in FILES:
        path = root / "identity" / f"{name}.md"
        if not path.exists():
            raise NotConfigured(f"File identitas tidak ada: {path}")
        meta, body = split_frontmatter(path.read_text("utf-8"))
        metas[name] = meta
        parts.append(f"## {name}\n{body}")
    p, v = metas["character_profile"], metas["visual_identity"]
    for key in ("name", "age", "language", "niche", "pillars"):
        if not p.get(key):
            raise NotConfigured(f"identity/character_profile.md: frontmatter '{key}' wajib diisi")
    if not v.get("visual_prompt"):
        raise NotConfigured("identity/visual_identity.md: frontmatter 'visual_prompt' wajib diisi")
    if int(p["age"]) < 18:
        raise NotConfigured("Karakter wajib berusia dewasa (18+).")
    refs = sorted(f for f in (root / "storage" / "references").iterdir() if f.suffix.lower() in IMAGE_EXT)
    return Identity(p["name"], int(p["age"]), p["language"], p["niche"], p.get("approved") is True, list(p["pillars"]),
                    v["visual_prompt"].strip(), "\n\n".join(parts), refs)
