from __future__ import annotations

from collections import defaultdict
from datetime import timedelta
from statistics import fmean

from sqlalchemy import select

from ..analytics.performance import by_content, results
from ..database.models import Experiment
from ..decision_engine import learning as L


def run(app) -> dict:
    """SKILL 09. Ubah strategi berdasarkan statistik. Setiap perubahan dicatat bersama buktinya."""
    rs, cfg, changes = results(app), app.settings.agent, {}
    contents = list(by_content(rs).values())
    seen = app.memory.get("operational", "optimizer") or {}
    if not contents or seen.get("contents") == len(contents):
        return {"changes": "tidak ada data baru"}

    history = defaultdict(list)
    pillars, formats = {p: [] for p in app.identity.pillars}, {f: [] for f in cfg.production.formats}
    for r, o in contents:
        history[f"{r.pillar}|{r.format}"].append(o)
        pillars.get(r.pillar, []).append(o)
        formats.get(r.format, []).append(o)
    app.memory.put("performance", "history", {k: {"mean": round(L.shrunk_mean(v), 4), "n": len(v)} for k, v in history.items()})

    if len(contents) >= cfg.learning.min_samples:
        for key, scores in (("pillar_weights", pillars), ("format_weights", formats)):
            new = {k: round(v, 4) for k, v in L.allocation(scores, cfg.learning.exploration).items()}
            app.memory.put("strategic", key, new)
            changes[key] = new
        old = app.scoring_weights()
        new = L.update_weights(old, cfg.decision.weights, [(r.scores, o) for r, o in contents], cfg.learning.learning_rate, cfg.learning.min_samples)
        app.memory.put("strategic", "scoring_weights", new)
        changes["scoring_weights"] = {k: round(v, 3) for k, v in new.items()}

        hours = {}
        for name, p in app.settings.enabled_platforms().items():
            d = defaultdict(list)
            for r in rs:
                if r.platform == name:
                    d[r.hour].append(r.outcome)
            if sum(map(len, d.values())) >= cfg.learning.min_samples:
                ranked = sorted({*d, *p.posting_hours}, key=lambda h: -L.shrunk_mean(d.get(h, [])))
                hours[name] = ranked[:max(2, len(p.posting_hours))]
        if hours:
            app.memory.put("strategic", "posting_hours", hours)
            changes["posting_hours"] = hours

    now, week = app.clock.now(), timedelta(days=7)
    recent = [r.engagement_rate for r in rs if now - r.published_at <= week + timedelta(hours=cfg.learning.maturity_hours)]
    prior = [r.engagement_rate for r in rs if week < now - r.published_at - timedelta(hours=cfg.learning.maturity_hours) <= 2 * week]
    cur, last = app.posts_per_day(), app.memory.written_at("strategic", "frequency")
    if last is None or now - last >= week:      # paling sering sekali seminggu
        n, why = L.next_frequency(cur, cfg.production.min_posts_per_day, cfg.production.max_posts_per_day, recent, prior, app.qc_pass_rate())
        if n != cur:
            app.memory.put("strategic", "frequency", {"posts_per_day": n})
            changes["posts_per_day"] = f"{cur} -> {n}: {why}"

    if concluded := _experiments(app, contents):
        changes["experiment"] = concluded
    app.memory.set_state("optimizer", {"contents": len(contents)})
    for k, v in changes.items():
        app.memory.decide("optimize." + k, str(v), f"berdasarkan {len(contents)} konten matang")
    return {"changes": changes}


def _experiments(app, contents) -> str | None:
    need = app.settings.agent.learning.experiment_min_per_arm
    with app.db.session() as s:
        e = s.scalar(select(Experiment).where(Experiment.status == "running").order_by(Experiment.id.desc()))
        if not e:
            return None
        a = [o for r, o in contents if r.experiment_id == e.id and r.arm == "a"]
        b = [o for r, o in contents if r.experiment_id == e.id and r.arm == "b"]
        if min(len(a), len(b)) < need:
            return None
        p = L.permutation_p(a, b)
        winner = "belum terbukti" if p >= 0.10 else (e.arm_a if fmean(a) > fmean(b) else e.arm_b)
        e.status, e.result = "concluded", {"mean_a": fmean(a), "mean_b": fmean(b), "n_a": len(a), "n_b": len(b), "p": p, "winner": winner}
        text = f"{e.variable}: {winner} (p={p:.2f}, n={len(a)}/{len(b)})"
    past = (app.memory.get("creative", "experiment_results") or {"items": []})["items"]
    app.memory.put("creative", "experiment_results", {"items": [*past, text][-20:]})
    return text
