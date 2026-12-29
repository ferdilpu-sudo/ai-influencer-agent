"""Memuat skills/*/SKILL.md. Isi file dipakai langsung sebagai instruksi LLM untuk skill itu."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from .errors import NotConfigured

REQUIRED = {"influencer-director", "research", "strategy", "personality", "ideation", "creative-director",
            "image-producer", "video-producer", "publisher", "analyst", "growth-optimizer"}


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    instructions: str


def split_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    head, sep, body = text[4:].partition("\n---\n")
    if not sep:
        raise NotConfigured("frontmatter YAML tidak ditutup dengan ---")
    return yaml.safe_load(head) or {}, body.strip()


class SkillRegistry:
    def __init__(self, folder: Path):
        self.skills: dict[str, Skill] = {}
        for f in sorted(folder.glob("*/SKILL.md")):
            meta, body = split_frontmatter(f.read_text("utf-8"))
            if meta.get("name") != f.parent.name or not meta.get("description") or not body:
                raise NotConfigured(f"{f}: butuh name (= nama folder), description, dan isi")
            self.skills[meta["name"]] = Skill(meta["name"], meta["description"], body)
        if missing := REQUIRED - set(self.skills):
            raise NotConfigured(f"Skill belum ada: {sorted(missing)}")

    def get(self, name: str) -> Skill:
        return self.skills[name]
