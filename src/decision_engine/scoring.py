from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from ..agent.config import FACTORS, Decision


@dataclass
class Candidate:
    title: str
    hook: str
    angle: str
    pillar: str
    format: str
    trend: str
    scores: dict[str, float]
    veto: str = ""
    total: float = 0.0
    status: str = "reserve"
    reason: str = ""
    extra: dict = field(default_factory=dict)


def weighted(scores: dict[str, float], weights: dict[str, float]) -> float:
    return sum(scores[f] * weights[f] for f in FACTORS)


def _tokens(t: str) -> set[str]:
    return {w for w in re.findall(r"\w+", t.lower()) if len(w) > 2}


def similarity(a: str, b: str) -> float:
    ta, tb = _tokens(a), _tokens(b)
    jaccard = len(ta & tb) / len(ta | tb) if ta | tb else 0.0
    return max(jaccard, SequenceMatcher(None, a.lower(), b.lower()).ratio() if jaccard > 0.2 else 0.0)


def blend_history(llm_score: float, hist_mean: float, n: int, strength: float = 5.0) -> float:
    """Tebakan LLM pelan-pelan digantikan data nyata. hist_mean berskala 0-1."""
    w = n / (n + strength)
    return (1 - w) * llm_score + w * hist_mean * 10


def select(cands: list[Candidate], cfg: Decision, weights: dict[str, float], pillar_weights: dict[str, float],
           recent_titles: list[str], want: int) -> list[Candidate]:
    """Isi total/status/reason tiap kandidat. Batas keras diperiksa sebelum peringkat."""
    seen = list(recent_titles)
    for c in cands:
        c.total = round(weighted(c.scores, weights), 3)
    eligible = []
    for c in sorted(cands, key=lambda c: -c.total):
        dup = max(((similarity(c.title, t), t) for t in seen), default=(0.0, ""))
        if c.veto:
            c.status, c.reason = "rejected", f"veto personality: {c.veto}"
        elif c.scores["brand_consistency"] < cfg.min_brand_score:
            c.status, c.reason = "rejected", f"brand {c.scores['brand_consistency']:.1f} < {cfg.min_brand_score}"
        elif dup[0] >= cfg.duplicate_similarity:
            c.status, c.reason = "rejected", f"mirip '{dup[1]}' ({dup[0]:.2f})"
        elif c.total < cfg.min_score:
            c.status, c.reason = "rejected", f"skor {c.total:.2f} < {cfg.min_score}"
        else:
            eligible.append(c)
            seen.append(c.title)
    # Pilih bertahap; pilar yang sudah terpilih dikurangi nilainya agar feed beragam.
    picked: list[Candidate] = []
    avg = 1 / max(len(pillar_weights), 1)
    while eligible and len(picked) < want:
        def rank(c: Candidate) -> float:
            boost = pillar_weights.get(c.pillar, avg) / avg
            return c.total * (0.8 + 0.2 * min(boost, 2)) - 1.0 * sum(p.pillar == c.pillar for p in picked)
        best = max(eligible, key=rank)
        eligible.remove(best)
        best.status, best.reason = "selected", f"skor {best.total:.2f}, bobot pilar {pillar_weights.get(best.pillar, avg):.2f}"
        picked.append(best)
    for c in eligible:
        c.reason = "layak, tetapi kuota siklus penuh"
    return cands
