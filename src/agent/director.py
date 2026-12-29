"""Master Agent. Menilai situasi, memutuskan, lalu mendelegasikan ke skill lewat workflow."""
from __future__ import annotations

from sqlalchemy import select

from ..agent.errors import BudgetExceeded, KillSwitchActive, ProviderError, QualityRejected, NotConfigured
from ..database.models import Content, ResearchReport
from ..decision_engine.policy import Plan, Situation, decide
from ..monitoring.log import event
from ..skillset import analyst, copywriter, creative, growth, ideation, producer, research, scheduler_skill, strategy
from ..analytics import collector
from ..publishing.publisher import Publisher

OPEN = ["planned", "briefed", "produced", "approved"]
LLM_COST_PER_CONTENT = 0.25     # perkiraan kasar untuk perencanaan; batas sebenarnya dijaga Budget


class Director:
    def __init__(self, app):
        self.app = app
        self.publisher = Publisher(app)

    # --- Phase B: menilai situasi ---
    def assess(self) -> Plan:
        app, cfg, now = self.app, self.app.settings.agent, self.app.clock.now()
        with app.db.session() as s:
            last = s.scalar(select(ResearchReport.created_at).order_by(ResearchReport.id.desc()).limit(1))
            backlog = len(s.scalars(select(Content.id).where(Content.status.in_([*OPEN, "scheduled"]))).all())
        strat = app.memory.written_at("strategic", "strategy")
        fm = cfg.production.formats
        plan = decide(Situation(
            research_age_h=(now - last).total_seconds() / 3600 if last else None,
            last_selection_accepted=(app.memory.get("operational", "last_selection") or {}).get("accepted"),
            strategy_age_d=(now - strat).total_seconds() / 86400 if strat else None,
            posts_per_day=app.posts_per_day(), buffer_days=cfg.production.buffer_days, max_per_cycle=cfg.production.max_per_cycle,
            backlog=backlog, recent_qc_pass_rate=app.qc_pass_rate(), budget_left=app.budget.remaining("total"),
            cost_per_content=LLM_COST_PER_CONTENT + sum(app.media_cost(f) for f in fm) / len(fm),
            max_research_age_h=cfg.research.max_age_hours, max_strategy_age_d=cfg.strategy.max_age_days))
        for kind, choice, reason in plan.reasons:
            app.memory.decide(kind, choice, reason)
        return plan

    def research(self): return research.run(self.app)
    def strategize(self): return strategy.run(self.app)
    def ideate(self, count: int): return ideation.run(self.app, count)

    # --- pipeline per konten ---
    def open_contents(self) -> list[int]:
        with self.app.db.session() as s:
            return list(s.scalars(select(Content.id).where(Content.status.in_(OPEN)).order_by(Content.id)))

    def fit_budget(self, content_id: int) -> None:
        """Turunkan format ke yang lebih murah bila sisa anggaran tidak cukup."""
        app = self.app
        with app.db.session() as s:
            c = s.get(Content, content_id)
            if c.status != "planned":
                return
            allowed = {f for p in app.settings.enabled_platforms().values() for f in p.formats}
            chain = [f for f in ("reel", "carousel", "image") if f in allowed]
            options = [c.format] + [f for f in chain[chain.index(c.format) + 1:]] if c.format in chain else chain
            room = min(app.budget.remaining("image"), app.budget.remaining("total"))
            for f in options:
                if app.media_cost(f, cheapest=True) <= room:
                    if f != c.format:
                        app.memory.decide("format", f, f"{c.format} terlalu mahal untuk sisa ${room:.2f}", content_id=content_id)
                        c.format = f
                    return
        raise BudgetExceeded(f"sisa anggaran ${room:.2f} tidak cukup untuk format apa pun")

    def brief(self, cid: int): creative.run(self.app, cid)
    def produce_assets(self, cid: int): producer.run(self.app, cid)
    def write_captions(self, cid: int): copywriter.run(self.app, cid)
    def schedule(self, cid: int): scheduler_skill.run(self.app, cid)

    def run_pipelines(self, engine) -> dict:
        out = {}
        for cid in self.open_contents():
            try:
                engine.run_steps("content_pipeline", {"content_id": cid})
                out[cid] = "scheduled"
            except KillSwitchActive:
                raise
            except BudgetExceeded as e:
                self._note(cid, str(e))
                self.app.memory.decide("defer", "tunda produksi", str(e), content_id=cid)
                out[cid] = "ditunda (anggaran)"
                break       # konten lain juga akan kehabisan anggaran
            except QualityRejected as e:
                self._cancel(cid, str(e))
                out[cid] = "dibatalkan (QC)"
            except (ProviderError, NotConfigured) as e:
                out[cid] = self._failed(cid, str(e))
        return out

    def _note(self, cid: int, msg: str) -> None:
        with self.app.db.session() as s:
            s.get(Content, cid).last_error = msg[:1000]

    def _cancel(self, cid: int, why: str) -> None:
        with self.app.db.session() as s:
            c = s.get(Content, cid)
            c.status, c.last_error = "cancelled", why[:1000]
        self.app.memory.decide("cancel", "batalkan konten", why, content_id=cid)
        event("content.cancelled", content_id=cid, reason=why)

    def _failed(self, cid: int, why: str) -> str:
        with self.app.db.session() as s:
            c = s.get(Content, cid)
            c.attempts += 1
            c.last_error = why[:1000]
            n = c.attempts
        event("content.failed", content_id=cid, attempt=n, error=why)
        if n >= self.app.settings.agent.production.max_attempts:
            self._cancel(cid, f"gagal {n} kali: {why}")
            return "dibatalkan (gagal berulang)"
        return "gagal, dicoba lagi siklus berikutnya"

    # --- Phase E-G ---
    def reconcile(self): return self.publisher.reconcile()
    def publish_due(self): return self.publisher.publish_due()
    def collect(self): return collector.run(self.app)
    def analyze(self): return analyst.run(self.app)
    def optimize(self): return growth.run(self.app)
