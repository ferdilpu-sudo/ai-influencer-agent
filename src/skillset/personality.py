from __future__ import annotations

from ..agent.schemas import PersonalityOut


def review(app, ideas: list[dict]) -> dict[int, tuple[float, str]]:
    """SKILL 03. index -> (skor brand, alasan veto atau '')."""
    out = app.llm.ask("personality", "Nilai kesesuaian setiap ide dengan karakter.", {"ideas": ideas}, PersonalityOut)
    return {v.index: (v.brand_consistency, v.reason if v.veto else "") for v in out.verdicts}
