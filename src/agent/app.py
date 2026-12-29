"""Merangkai semua komponen untuk satu mode operasi."""
from __future__ import annotations

import secrets
from datetime import timedelta
from pathlib import Path

from sqlalchemy import desc, func, select

from ..database.models import Asset, ResearchReport
from ..database.session import Database
from ..memory.store import MemoryStore
from ..monitoring.budget import Budget
from ..monitoring.killswitch import KillSwitch
from ..providers import registry
from ..providers.base import ImageRequest, VideoRequest
from ..providers.http import Http
from ..providers.mock import MockLLM
from ..providers.router import MediaRouter
from ..publishing.assets import PublicFolder
from .clock import Clock
from .config import Settings, load_settings
from .errors import NotConfigured
from .identity import load_identity
from .llm import ClaudeLLM
from .skills import SkillRegistry


class App:
    def __init__(self, settings: Settings, clock: Clock | None = None, llm=None, http: Http | None = None):
        self.settings, self.clock = settings, clock or Clock()
        self.skills = SkillRegistry(settings.root / "skills")
        self.identity = load_identity(settings.root)
        if settings.mode != "mock":
            self.require_ready()
        self.db = Database(settings.database_url, settings.mode, self.clock)
        self.memory = MemoryStore(self.db, self.clock)
        self.kill = KillSwitch(settings.root)
        self.budget = Budget(settings.budget, self.db, self.clock, self.kill, settings.agent.timezone)
        self.http = http or Http(self.clock)
        self.llm = llm or (MockLLM(self.budget) if settings.mode == "mock" else
                           ClaudeLLM(settings.agent.llm, self.skills, self.identity, self.budget))
        image, video = registry.media(settings, self.http)
        self.router = MediaRouter(image, video, settings.providers, settings.budget, self.budget, self.memory, self.clock, self.db,
                                  settings.root / "storage" / "generated")
        self.research = registry.research(settings, self.llm)
        self.social = registry.social(settings, self.http, self.clock, self.identity.pillars)
        self.assets = PublicFolder(settings.root / "storage" / "published", self.http)
        self.run_token = secrets.token_hex(4)   # nama berkas publik tidak bisa ditebak

    def require_ready(self) -> None:
        if not self.identity.approved:
            raise NotConfigured("Identitas belum disetujui. Tinjau folder identity/, lalu set approved: true di character_profile.md")
        if not self.identity.references:
            raise NotConfigured("Belum ada foto referensi di storage/references/. Tanpa itu konsistensi wajah tidak bisa dijaga atau diperiksa.")

    # --- keadaan strategi saat ini (hasil belajar, atau default konfigurasi) ---
    def scoring_weights(self) -> dict[str, float]:
        return self.memory.get("strategic", "scoring_weights") or dict(self.settings.agent.decision.weights)

    def pillar_weights(self) -> dict[str, float]:
        w = self.memory.get("strategic", "pillar_weights") or {}
        ps = self.identity.pillars
        return w if set(w) == set(ps) else {p: 1 / len(ps) for p in ps}

    def posts_per_day(self) -> int:
        return (self.memory.get("strategic", "frequency") or {}).get("posts_per_day", self.settings.agent.production.posts_per_day)

    def latest_research(self) -> dict | None:
        with self.db.session() as s:
            r = s.scalar(select(ResearchReport).order_by(desc(ResearchReport.id)).limit(1))
            return r.data if r else None

    def qc_pass_rate(self, days: int = 7) -> float | None:
        with self.db.session() as s:
            n = dict(s.execute(select(Asset.status, func.count()).where(Asset.created_at >= self.clock.now() - timedelta(days=days),
                                                                      Asset.status.in_(["approved", "rejected"])).group_by(Asset.status)).all())
        total = sum(n.values())
        return n.get("approved", 0) / total if total >= 5 else None

    # --- biaya ---
    def media_cost(self, fmt: str, cheapest: bool = False) -> float:
        p, f = self.settings.agent.production, self.router.cheapest if cheapest else self.router.typical
        image = f("image", ImageRequest(""))
        if fmt == "reel":
            return p.reel_shots * (image + f("video", VideoRequest("", p.shot_seconds)))
        return image * (p.carousel_slides if fmt == "carousel" else 1)

    def feasibility(self, fmt: str) -> float:
        """10 = gratis, 0 = menghabiskan seluruh sisa anggaran hari ini."""
        left = self.budget.remaining("total")
        return 0.0 if left <= 0 else round(max(0.0, 10 * (1 - self.media_cost(fmt) / left)), 2)


def build(root: str | Path | None = None, mode: str | None = None, clock: Clock | None = None, **kw) -> App:
    return App(load_settings(root, mode), clock, **kw)
