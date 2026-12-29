from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from croniter import croniter

from ..agent.errors import KillSwitchActive
from ..monitoring.log import event
from .engine import Engine
from .lease import Busy


class Scheduler:
    """`tick` aman dipanggil sesering apa pun: dari daemon, cron, systemd timer, atau n8n."""

    def __init__(self, engine: Engine):
        self.engine, self.app = engine, engine.app

    def due(self) -> list[str]:
        now, out = self.app.clock.now().astimezone(ZoneInfo(self.app.settings.agent.timezone)), []
        for w in self.engine.workflows.values():
            if not w.schedule:
                continue
            prev = croniter(w.schedule.cron, now).get_prev(datetime)
            st = self.app.memory.get("operational", f"cron:{w.name}")
            if st is None:      # pertama kali: mulai dari jadwal berikutnya
                self.app.memory.set_state(f"cron:{w.name}", {"last": now.isoformat()})
            elif datetime.fromisoformat(st["last"]) < prev:
                out.append(w.name)      # jadwal terlewat dijalankan sekali saja
        return out

    def tick(self) -> dict[str, str]:
        out = {}
        for name in self.due():
            try:
                run = self.engine.run(name)
            except Busy:
                out[name] = "busy"
                break
            except KillSwitchActive:
                out[name] = "halted"
                break
            self.app.memory.set_state(f"cron:{name}", {"last": self.app.clock.now().isoformat()})
            out[name] = run.status
        return out

    def forever(self, interval: float = 30) -> None:
        event("daemon.start", mode=self.app.settings.mode)
        while True:
            try:
                self.tick()
            except Exception as e:      # daemon harus tetap hidup
                event("daemon.tick_error", level=40, error=repr(e))
            self.app.clock.sleep(interval)
