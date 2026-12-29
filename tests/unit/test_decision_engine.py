import random

import pytest

from influencer.agent.config import FACTORS, Decision
from influencer.decision_engine import learning as L
from influencer.decision_engine.policy import Situation, decide
from influencer.decision_engine.scoring import Candidate, blend_history, select

W = dict(zip(FACTORS, (0.25, 0.20, 0.20, 0.15, 0.10, 0.10)))
CFG = Decision(min_score=6.5, min_brand_score=6, duplicate_similarity=0.6, weights=W)


def cand(title, v=8.0, pillar="a", veto="", **over):
    return Candidate(title, "", "", pillar, "image", "", {**{f: v for f in FACTORS}, **over}, veto)


def pick(cands, want=3, recent=(), pw=None):
    return {c.title: c for c in select(cands, CFG, W, pw or {"a": .5, "b": .5}, list(recent), want)}


def test_brand_floor_beats_high_total():
    r = pick([cand("viral sekali", 10, brand_consistency=5)])
    assert r["viral sekali"].total > 8.5 and r["viral sekali"].status == "rejected"


def test_veto_low_score_and_duplicates_rejected():
    r = pick([cand("satu ide", veto="mengaku manusia"), cand("lemah", 5), cand("ngopi pagi saat hujan turun"), cand("ngopi pagi saat hujan deras turun", 7)],
             recent=[])
    assert [r[t].status for t in r] == ["rejected", "rejected", "selected", "rejected"]
    assert pick([cand("ngopi pagi saat hujan")], recent=["Ngopi pagi saat hujan"])["ngopi pagi saat hujan"].status == "rejected"


def test_pillar_diversity():
    r = pick([cand("kopi tubruk", 9), cand("gelas retak", 8.9), cand("naik kereta", 8.5, "b")], want=2)
    assert r["naik kereta"].status == "selected" and r["gelas retak"].status == "reserve"


def test_history_gradually_replaces_guess():
    assert blend_history(9, 0.2, 0) == 9
    assert blend_history(9, 0.2, 5) == pytest.approx(5.5)
    assert blend_history(9, 0.2, 500) < 2.1


BASE = dict(research_age_h=1, last_selection_accepted=2, strategy_age_d=1, posts_per_day=2, buffer_days=2, max_per_cycle=3, backlog=0,
            recent_qc_pass_rate=0.9, budget_left=10, cost_per_content=1, max_research_age_h=24, max_strategy_age_d=7)


@pytest.mark.parametrize("change, attr, want", [
    ({}, "produce_count", 3), ({"backlog": 4}, "production_needed", False), ({"budget_left": 1.5}, "produce_count", 1),
    ({"budget_left": 0}, "production_needed", False), ({"recent_qc_pass_rate": 0.2}, "produce_count", 1),
    ({"research_age_h": 30}, "research_needed", True), ({"last_selection_accepted": 0}, "research_needed", True),
    ({"research_age_h": None}, "research_needed", True), ({}, "research_needed", False), ({"strategy_age_d": 8}, "strategy_needed", True)])
def test_policy(change, attr, want):
    p = decide(Situation(**{**BASE, **change}))
    assert getattr(p, attr) == want and len(p.reasons) == 3


def test_weights_follow_evidence_and_stay_bounded():
    rng, w = random.Random(1), dict(W)
    samples = []
    for _ in range(40):
        s = {f: rng.uniform(5, 10) for f in FACTORS}
        samples.append((s, s["creative_originality"] / 10 - s["brand_consistency"] / 20))
    for _ in range(50):
        w = L.update_weights(w, W, samples, 0.25, 8)
    assert w["creative_originality"] > W["creative_originality"] * 1.4
    assert w["brand_consistency"] >= L.BRAND_FLOOR - 1e-9
    assert sum(w.values()) == pytest.approx(1)
    assert L.update_weights(W, W, samples[:7], 0.25, 8) == W


def test_allocation_keeps_exploring():
    a = L.allocation({"x": [1.0] * 50, "y": [0.0] * 50, "z": []}, 0.2)
    assert a["x"] > a["z"] > a["y"] >= 0.2 / 3 and sum(a.values()) == pytest.approx(1)


def test_permutation_and_frequency():
    assert L.permutation_p([.9, .8, .85, .95, .9], [.1, .2, .15, .1, .2]) < 0.05
    assert L.permutation_p([.5, .6, .4, .5, .5], [.5, .4, .6, .5, .5]) > 0.5
    assert L.next_frequency(2, 1, 3, [.05] * 4, [.1] * 4, 1)[0] == 1
    assert L.next_frequency(2, 1, 3, [.12] * 4, [.1] * 4, 0.9)[0] == 3
    assert L.next_frequency(2, 1, 3, [.12] * 4, [.1] * 4, 0.5)[0] == 2
    assert L.next_frequency(1, 1, 3, [.05] * 4, [.1] * 4, 1)[0] == 1


def test_percentiles():
    assert L.percentile_ranks([1, 2, 3]) == [0, .5, 1] and L.percentile_ranks([5, 5]) == [.5, .5]
