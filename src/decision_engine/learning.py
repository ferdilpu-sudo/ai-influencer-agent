"""Pembelajaran statistik murni: tanpa LLM, bisa diuji, semua perubahan dibatasi."""
from __future__ import annotations

import random
from statistics import fmean

from ..agent.config import FACTORS

BRAND_FLOOR = 0.15


def shrunk_mean(xs: list[float], prior: float = 0.5, strength: float = 3.0) -> float:
    return (sum(xs) + prior * strength) / (len(xs) + strength)


def percentile_ranks(xs: list[float]) -> list[float]:
    n = len(xs)
    if n == 1:
        return [0.5]
    return [(sum(y < x for y in xs) + 0.5 * (sum(y == x for y in xs) - 1)) / (n - 1) for x in xs]


def correlation(xs: list[float], ys: list[float]) -> float:
    mx, my = fmean(xs), fmean(ys)
    sx = sum((x - mx) ** 2 for x in xs) ** 0.5
    sy = sum((y - my) ** 2 for y in ys) ** 0.5
    if sx < 1e-9 or sy < 1e-9:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sx * sy)


def update_weights(current: dict[str, float], base: dict[str, float], samples: list[tuple[dict, float]],
                   rate: float, min_samples: int) -> dict[str, float]:
    """Naikkan bobot faktor yang benar-benar berkorelasi dengan hasil. Dibatasi 0.5x-2x bobot awal."""
    if len(samples) < min_samples:
        return dict(current)
    ys = [y for _, y in samples]
    new = {}
    for f in FACTORS:
        r = correlation([s[f] for s, _ in samples], ys)
        new[f] = min(max(current[f] * (1 + rate * r), base[f] * 0.5), base[f] * 2)
    total = sum(new.values())
    new = {f: v / total for f, v in new.items()}
    if new["brand_consistency"] < BRAND_FLOOR:
        rest = 1 - new["brand_consistency"]
        new = {f: BRAND_FLOOR if f == "brand_consistency" else v * (1 - BRAND_FLOOR) / rest for f, v in new.items()}
    return new


def allocation(scores: dict[str, list[float]], exploration: float) -> dict[str, float]:
    """Porsi per pilar/format: ikut performa, tetapi `exploration` selalu dibagi rata."""
    if not scores:
        return {}
    means = {k: shrunk_mean(v) ** 2 for k, v in scores.items()}
    total, n = sum(means.values()), len(means)
    return {k: (1 - exploration) * m / total + exploration / n for k, m in means.items()}


def permutation_p(a: list[float], b: list[float], rounds: int = 4000, seed: int = 0) -> float:
    rng, pool, observed = random.Random(seed), a + b, abs(fmean(a) - fmean(b))
    hits = 0
    for _ in range(rounds):
        rng.shuffle(pool)
        hits += abs(fmean(pool[:len(a)]) - fmean(pool[len(a):])) >= observed - 1e-12
    return (hits + 1) / (rounds + 1)


def next_frequency(current: int, lo: int, hi: int, recent_er: list[float], prior_er: list[float],
                   qc_pass_rate: float | None) -> tuple[int, str]:
    if len(recent_er) < 4 or len(prior_er) < 4:
        return current, "data belum cukup"
    a, b = fmean(recent_er), fmean(prior_er)
    if b > 0 and a < 0.75 * b:
        return max(lo, current - 1), f"engagement turun {1 - a / b:.0%}, kurangi frekuensi demi kualitas"
    if b > 0 and a > 1.10 * b and (qc_pass_rate is None or qc_pass_rate >= 0.8):
        return min(hi, current + 1), f"engagement naik {a / b - 1:.0%}, tambah frekuensi"
    return current, "engagement stabil"
