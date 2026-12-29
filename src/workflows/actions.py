"""Nama aksi yang boleh dipakai di workflows/*.yaml -> metode Director."""
from __future__ import annotations


def _assess(e, ctx):
    p = e.director.assess()
    ctx.update(research_needed=p.research_needed, strategy_needed=p.strategy_needed, production_needed=p.production_needed, produce_count=p.produce_count)
    return {k: ctx[k] for k in ("research_needed", "strategy_needed", "produce_count")}


ACTIONS = {
    "director.assess": _assess,
    "research.run": lambda e, c: e.director.research(),
    "strategy.run": lambda e, c: e.director.strategize(),
    "ideation.run": lambda e, c: e.director.ideate(c["produce_count"]),
    "pipeline.run_all": lambda e, c: e.director.run_pipelines(e),
    "content.fit_budget": lambda e, c: e.director.fit_budget(c["content_id"]),
    "creative-director.brief": lambda e, c: e.director.brief(c["content_id"]),
    "producer.assets": lambda e, c: e.director.produce_assets(c["content_id"]),
    "publisher.captions": lambda e, c: e.director.write_captions(c["content_id"]),
    "publisher.schedule": lambda e, c: e.director.schedule(c["content_id"]),
    "publisher.reconcile": lambda e, c: e.director.reconcile(),
    "publisher.publish_due": lambda e, c: e.director.publish_due(),
    "analyst.collect": lambda e, c: e.director.collect(),
    "analyst.analyze": lambda e, c: e.director.analyze(),
    "growth-optimizer.run": lambda e, c: e.director.optimize(),
}
