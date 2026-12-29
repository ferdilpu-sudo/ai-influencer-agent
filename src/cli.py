from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone

from sqlalchemy import desc, func, select

from .agent.app import build
from .agent.clock import SimClock
from .agent.config import load_settings
from .agent.errors import InfluencerError
from .database.models import Content, Decision, Idea, Post, WorkflowRun
from .monitoring import log
from .monitoring.health import report
from .monitoring.killswitch import KillSwitch
from .orchestrator.engine import Engine
from .orchestrator.scheduler import Scheduler


def show(x) -> None:
    print(json.dumps(x, ensure_ascii=False, indent=2, default=str))


def status(app) -> dict:
    with app.db.session() as s:
        count = lambda m: dict(s.execute(select(m.status, func.count()).group_by(m.status)).all())
        return {
            "mode": app.settings.mode, "karakter": app.identity.name, "kill_switch": app.kill.active(), "anggaran": app.budget.summary(),
            "konten": count(Content), "posting": count(Post), "posting_per_hari": app.posts_per_day(),
            "bobot_pilar": app.pillar_weights(), "bobot_skor": {k: round(v, 3) for k, v in app.scoring_weights().items()},
            "perlu_manusia": [f"#{p.id} {p.platform} {p.status}: {p.error}" for p in s.scalars(select(Post).where(Post.status.in_(["unknown", "awaiting_human", "failed"])).order_by(desc(Post.id)).limit(10))],
            "workflow_terakhir": [f"{r.workflow} {r.status} {r.started_at:%Y-%m-%d %H:%M}Z" for r in s.scalars(select(WorkflowRun).where(WorkflowRun.workflow != "publish_queue").order_by(desc(WorkflowRun.id)).limit(5))],
            "keputusan_terakhir": [f"{d.kind}: {d.choice[:80]} ({d.reason[:140]})" for d in s.scalars(select(Decision).order_by(desc(Decision.id)).limit(8))],
        }


def posts(app, limit: int) -> list[dict]:
    with app.db.session() as s:
        rows = s.execute(select(Post, Content, Idea).join(Content, Post.content_id == Content.id).join(Idea, Content.idea_id == Idea.id)
                         .order_by(desc(Post.due_at)).limit(limit)).all()
        return [{"id": p.id, "platform": p.platform, "status": p.status, "judul": i.title, "format": c.format, "jadwal": p.due_at, "terbit": p.published_at,
                 "url": p.url, "media": c.media, "caption": (c.captions or {}).get(p.platform), "catatan": p.error} for p, c, i in rows]


def simulate(root, days: int) -> dict:
    """Operasi berhari-hari dalam hitungan menit, seluruhnya tiruan, di database terpisah."""
    start = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    settings = load_settings(root, "mock")
    import os
    path = settings.root / "data" / f"simulasi-{start:%Y%m%d%H}-{os.getpid()}.db"
    path.parent.mkdir(exist_ok=True)
    os.environ["DATABASE_URL"] = f"sqlite:///{path}"
    app = build(root, "mock", SimClock(start))
    sched, end = Scheduler(Engine(app)), start + timedelta(days=days)
    while app.clock.now() < end:
        sched.tick()
        app.clock.advance(minutes=30)
    return {**status(app), "database": str(path)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="influencer", description="AI Influencer Director")
    ap.add_argument("--root", help="folder proyek (default: folder saat ini)")
    ap.add_argument("--mode", choices=["mock", "dry_run", "live"])
    ap.add_argument("--quiet", action="store_true", help="log hanya ke data/agent.log")
    sub = ap.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("doctor", help="periksa kesiapan"); d.add_argument("--online", action="store_true", help="uji baca API sosial")
    sub.add_parser("status", help="ringkasan keadaan")
    r = sub.add_parser("run", help="jalankan satu workflow sekarang"); r.add_argument("workflow")
    sub.add_parser("tick", help="jalankan workflow yang jatuh tempo, lalu keluar (cron / n8n)")
    sub.add_parser("daemon", help="berjalan terus")
    p = sub.add_parser("posts", help="daftar posting dan caption"); p.add_argument("--limit", type=int, default=10)
    x = sub.add_parser("resolve", help="selesaikan posting 'unknown' setelah dicek manual")
    x.add_argument("post_id", type=int); g = x.add_mutually_exclusive_group(required=True)
    g.add_argument("--published", metavar="REMOTE_ID"); g.add_argument("--retry", action="store_true", help="sudah dipastikan TIDAK terbit")
    k = sub.add_parser("kill", help="hentikan semua operasi"); k.add_argument("reason", nargs="?", default="manual")
    sub.add_parser("resume", help="lepas kill switch")
    m = sub.add_parser("simulate", help="simulasi tiruan"); m.add_argument("--days", type=int, default=14)
    a = ap.parse_args(argv)
    try:
        settings = load_settings(a.root, a.mode)
        log.setup(settings.root, not a.quiet and a.cmd in {"run", "tick", "daemon"})
        if a.cmd in {"kill", "resume"}:
            ks = KillSwitch(settings.root)
            ks.engage(a.reason) if a.cmd == "kill" else ks.release()
            print("Kill switch AKTIF." if ks.active() else "Kill switch dilepas.")
            return 0
        if a.cmd == "doctor":
            rows = report(a.root, a.mode, a.online)
            for name, ok, detail in rows:
                print(f"[{'OK' if ok else '--'}] {name}{': ' + detail if detail else ''}")
            return 0 if all(ok for _, ok, _ in rows) else 1
        if a.cmd == "simulate":
            show(simulate(a.root, a.days))
            return 0
        app = build(a.root, a.mode)
        if a.cmd == "status":
            show(status(app))
        elif a.cmd == "posts":
            show(posts(app, a.limit))
        elif a.cmd == "resolve":
            with app.db.session() as s:
                row = s.get(Post, a.post_id)
                if row is None or row.status not in {"unknown", "awaiting_human", "failed"}:
                    raise InfluencerError("Post tidak ditemukan atau tidak perlu diselesaikan")
                if a.retry:
                    row.status, row.handle, row.attempts, row.due_at = "scheduled", None, 0, app.clock.now()
                    s.get(Content, row.content_id).status = "scheduled"
                else:
                    row.status, row.remote_id, row.published_at = "published", a.published, row.published_at or app.clock.now()
                    s.get(Content, row.content_id).status = "published"
            app.memory.audit("publish.resolved", post_id=a.post_id, action="retry" if a.retry else "published")
            print("Tersimpan.")
        elif a.cmd == "run":
            run = Engine(app).run(a.workflow)
            show({"workflow": run.workflow, "status": run.status, "steps": run.steps})
            return 0 if run.status == "ok" else 1
        elif a.cmd == "tick":
            show(Scheduler(Engine(app)).tick())
        elif a.cmd == "daemon":
            Scheduler(Engine(app)).forever()
        return 0
    except InfluencerError as e:
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
