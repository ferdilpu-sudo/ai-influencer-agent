"""Menjalankan workflows/*.yaml: urutan langkah, syarat `when`, dan kebijakan `on_error`."""
from __future__ import annotations

from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict

from ..agent.director import Director
from ..agent.errors import BudgetExceeded, InfluencerError, KillSwitchActive, NotConfigured
from ..database.models import WorkflowRun
from ..monitoring.log import event, redact
from ..workflows.actions import ACTIONS
from .lease import Busy, lease


class Step(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    uses: str
    when: str | None = None
    on_error: Literal["abort", "continue"] = "abort"


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cron: str


class Workflow(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str
    description: str = ""
    schedule: Schedule | None = None
    steps: list[Step]


class Engine:
    def __init__(self, app):
        self.app, self.director = app, Director(app)
        self.workflows: dict[str, Workflow] = {}
        for f in sorted((app.settings.root / "workflows").glob("*.yaml")):
            w = Workflow.model_validate(yaml.safe_load(f.read_text("utf-8")))
            if w.name != f.stem:
                raise NotConfigured(f"{f}: name harus sama dengan nama file")
            for st in w.steps:
                if st.uses not in ACTIONS:
                    raise NotConfigured(f"{f}: aksi '{st.uses}' tidak dikenal; pilihan: {sorted(ACTIONS)}")
            self.workflows[w.name] = w
        self._renew = lambda: None

    def run_steps(self, name: str, ctx: dict[str, Any], log: list | None = None) -> dict[str, Any]:
        for st in self.workflows[name].steps:
            self.app.kill.ensure_running()
            self._renew()
            if st.when and not ctx.get(st.when):
                if log is not None:
                    log.append({"step": st.name, "status": "skipped"})
                continue
            try:
                out = ACTIONS[st.uses](self, ctx)
            except (KillSwitchActive, Busy):
                raise
            except Exception as e:
                if log is None:         # pipeline per konten: Director yang menangani
                    raise
                kind = "deferred" if isinstance(e, BudgetExceeded) else "failed"
                log.append({"step": st.name, "status": kind, "error": redact(f"{type(e).__name__}: {e}")[:800]})
                event("step." + kind, step=st.name, error=str(e))
                if not isinstance(e, InfluencerError):
                    event("step.unexpected", step=st.name, level=40, error=repr(e))
                if st.on_error == "abort":
                    ctx["aborted"] = True
                    break
            else:
                if log is not None:
                    log.append({"step": st.name, "status": "ok", "result": out})
        return ctx

    def run(self, name: str) -> WorkflowRun:
        if name not in self.workflows:
            raise NotConfigured(f"workflow '{name}' tidak ada; pilihan: {sorted(self.workflows)}")
        app = self.app
        app.kill.ensure_running()
        with lease(app) as renew:
            self._renew = app.router.heartbeat = renew
            run = WorkflowRun(workflow=name, started_at=app.clock.now(), status="running", steps=[])
            with app.db.session() as s:
                s.add(run)
            log: list[dict] = []
            status = "crashed"
            try:
                ctx = self.run_steps(name, {}, log)
                bad = [x for x in log if x["status"] in {"failed", "deferred"}]
                status = "failed" if ctx.get("aborted") else "partial" if bad else "ok"
            except KillSwitchActive as e:
                status = "halted"
                log.append({"step": "-", "status": "halted", "error": str(e)})
            finally:
                self._renew = app.router.heartbeat = lambda: None
                with app.db.session() as s:
                    row = s.get(WorkflowRun, run.id)
                    row.finished_at, row.status, row.steps = app.clock.now(), status, log
                    run = row
                event("workflow.done", workflow=name, status=status)
            return run
