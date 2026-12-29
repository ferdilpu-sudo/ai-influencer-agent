"""Apa yang perlu dikerjakan sekarang? Aturan deterministik supaya setiap keputusan bisa diaudit."""
from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Situation:
    research_age_h: float | None
    last_selection_accepted: int | None
    strategy_age_d: float | None
    posts_per_day: int
    buffer_days: int
    max_per_cycle: int
    backlog: int                    # konten berjalan + menunggu jadwal
    recent_qc_pass_rate: float | None
    budget_left: float
    cost_per_content: float
    max_research_age_h: float
    max_strategy_age_d: float


@dataclass
class Plan:
    research_needed: bool = False
    strategy_needed: bool = False
    production_needed: bool = False
    produce_count: int = 0
    reasons: list[tuple[str, str, str]] = field(default_factory=list)  # (kind, choice, reason)


def decide(s: Situation) -> Plan:
    p = Plan()

    if s.research_age_h is None:
        p.research_needed, why = True, "belum pernah ada riset"
    elif s.research_age_h >= s.max_research_age_h:
        p.research_needed, why = True, f"riset terakhir {s.research_age_h:.0f} jam lalu"
    elif s.last_selection_accepted == 0:
        p.research_needed, why = True, "seleksi terakhir tidak menghasilkan ide layak, butuh bahan baru"
    else:
        why = "riset masih segar"
    p.reasons.append(("research", "ya" if p.research_needed else "tidak", why))

    if s.strategy_age_d is None or s.strategy_age_d >= s.max_strategy_age_d:
        p.strategy_needed = True
    p.reasons.append(("strategy", "ya" if p.strategy_needed else "tidak",
                      "belum ada strategi" if s.strategy_age_d is None else f"strategi berumur {s.strategy_age_d:.1f} hari"))

    target = s.posts_per_day * s.buffer_days
    n = min(max(0, target - s.backlog), s.max_per_cycle)
    why = f"target stok {target}, tersedia {s.backlog}"
    if n and s.recent_qc_pass_rate is not None and s.recent_qc_pass_rate < 0.4:
        n, why = 1, why + f"; QC lolos hanya {s.recent_qc_pass_rate:.0%}, kualitas diprioritaskan"
    affordable = int(s.budget_left / s.cost_per_content) if s.cost_per_content > 0 else n
    if n > affordable:
        n, why = affordable, why + f"; anggaran ${s.budget_left:.2f} hanya cukup {affordable}"
    p.produce_count, p.production_needed = n, n > 0
    p.reasons.append(("production", str(n), why))
    return p
