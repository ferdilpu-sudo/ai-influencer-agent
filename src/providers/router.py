"""Memilih provider media: prioritas -> anggaran -> kesehatan -> retry terbatas -> fallback."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select

from ..agent.config import BudgetConfig, ProvidersConfig
from ..agent.errors import BudgetExceeded, NotConfigured, ProviderError
from ..database.models import Asset
from ..monitoring.log import event
from .base import ImageRequest, Job, MediaProvider, VideoRequest


class MediaRouter:
    def __init__(self, image: list, video: list, cfg: ProvidersConfig, budget_cfg: BudgetConfig, budget, memory, clock, db, folder: Path):
        self.pools = {"image": image, "video": video}
        self.heartbeat = lambda: None      # diisi Engine: perpanjang lease selama menunggu
        self.cfg, self.limits, self.budget, self.memory, self.clock, self.db, self.folder = cfg, budget_cfg, budget, memory, clock, db, folder

    # --- circuit breaker, tersimpan lintas proses ---
    def _open(self, key: str) -> bool:
        st = self.memory.get("operational", f"breaker:{key}") or {}
        return bool(st.get("until")) and datetime.fromisoformat(st["until"]) > self.clock.now()

    def _record(self, key: str, ok: bool, error: str = "") -> None:
        name = f"breaker:{key}"
        st = self.memory.get("operational", name) or {"failures": 0}
        if ok:
            if st["failures"]:
                self.memory.set_state(name, {"failures": 0})
            return
        n = st["failures"] + 1
        new = {"failures": n, "error": error[:300]}
        if n >= self.cfg.circuit_breaker.failures:
            new = {"failures": 0, "error": error[:300],
                   "until": (self.clock.now() + timedelta(minutes=self.cfg.circuit_breaker.cooldown_minutes)).isoformat()}
            event("provider.circuit_open", provider=key)
        self.memory.set_state(name, new)

    def cheapest(self, kind: str, req) -> float:
        return min((p.estimate(req) for p in self.pools[kind]), default=0.0)

    def typical(self, kind: str, req) -> float:
        return self.pools[kind][0].estimate(req) if self.pools[kind] else 0.0

    # --- produksi ---
    def _start(self, p: MediaProvider, kind: str, req) -> Job:
        if kind == "image":
            return p.generate_image(req)
        return p.image_to_video(req) if req.image else p.generate_video(req)

    def _wait(self, p: MediaProvider, job: Job) -> Job:
        waited = 0.0
        while job.status == "running":
            if waited >= self.cfg.polling.timeout_seconds:
                raise ProviderError(f"{p.key}: pekerjaan {job.id} belum selesai; akan dilanjutkan siklus berikutnya")
            self.budget.kill.ensure_running()
            self.heartbeat()
            self.clock.sleep(self.cfg.polling.interval_seconds)
            waited += self.cfg.polling.interval_seconds
            job = p.check_status(job.id)
        return job

    def _update(self, asset_id: int, **values) -> Asset:
        with self.db.session() as s:
            a = s.get(Asset, asset_id)
            for k, v in values.items():
                setattr(a, k, v)
            return a

    def _finish(self, p: MediaProvider, asset: Asset, job: Job, kind: str) -> Asset | None:
        job = self._wait(p, job)
        if job.status == "failed":
            self._update(asset.id, status="failed", qc={"error": job.error})
            self.budget.settle(asset.ledger_id)     # konservatif: anggap tetap ditagih
            self._record(p.key, False, job.error)
            event("provider.job_failed", provider=p.key, error=job.error)
            return None
        dest = self.folder / f"c{asset.content_id}_{asset.slot}_a{asset.id}{'.png' if kind == 'image' else '.mp4'}"
        p.retrieve_result(job, dest)
        self.budget.settle(asset.ledger_id)
        self._record(p.key, True)
        return self._update(asset.id, status="ready", path=str(dest))

    def _resume(self, kind: str, content_id: int, slot: str) -> Asset | None:
        """Pekerjaan yang sudah dibayar tetapi terputus: ambil hasilnya, jangan bayar lagi."""
        with self.db.session() as s:
            rows = s.scalars(select(Asset).where(Asset.content_id == content_id, Asset.slot == slot, Asset.kind == kind,
                                                 Asset.status == "pending", Asset.job_id.is_not(None))).all()
        for a in rows:
            p = next((p for p in self.pools[kind] if p.key == a.provider), None)
            if p and (done := self._finish(p, a, Job(a.job_id, "running"), kind)):
                return done
        return None

    def generate(self, kind: str, req: ImageRequest | VideoRequest, content_id: int, slot: str) -> Asset:
        if resumed := self._resume(kind, content_id, slot):
            return resumed
        errors, tried, over_budget = [], 0, None
        for p in self.pools[kind]:
            if tried > self.limits.provider_fallback_limit:
                break
            if self._open(p.key):
                errors.append(f"{p.key}: dijeda circuit breaker")
                continue
            tried += 1
            for attempt in range(self.limits.retry_limit + 1):
                try:
                    ledger = self.budget.reserve(kind, p.key, p.estimate(req), slot, content_id)
                except BudgetExceeded as e:
                    over_budget = e
                    errors.append(str(e))
                    break       # coba provider berikutnya yang lebih murah
                try:
                    job = self._start(p, kind, req)
                except NotConfigured as e:
                    self.budget.release(ledger)
                    errors.append(f"{p.key}: {e}")
                    break
                except ProviderError as e:
                    (self.budget.release if e.retryable else self.budget.settle)(ledger)
                    self._record(p.key, False, str(e))
                    errors.append(f"{p.key}: {e}")
                    event("provider.error", provider=p.key, attempt=attempt + 1, error=str(e), retryable=e.retryable)
                    if not e.retryable:
                        break
                    if attempt < self.limits.retry_limit:
                        self.clock.sleep(2 ** attempt * 3)
                    continue
                with self.db.session() as s:
                    asset = Asset(content_id=content_id, created_at=self.clock.now(), slot=slot, kind=kind, provider=p.key,
                                  prompt=req.prompt, job_id=job.id or None, ledger_id=ledger, status="pending", qc={})
                    s.add(asset)
                if done := self._finish(p, asset, job, kind):
                    return done
                errors.append(f"{p.key}: pekerjaan gagal")
                break
        if over_budget and all("nggaran" in e or "melebihi" in e or "dijeda" in e for e in errors):
            raise over_budget
        raise ProviderError(f"Semua provider {kind} gagal: " + " | ".join(errors))
