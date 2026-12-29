import shutil
from datetime import timedelta

import pytest
from sqlalchemy import select

from influencer.agent.app import build
from influencer.agent.errors import KillSwitchActive, NotConfigured, OutcomeUnknown, ProviderError
from influencer.agent.schemas import ContentQCOut, IdeasOut, VisualQCOut
from influencer.database.models import Asset, Content, Decision, Experiment, LedgerEntry, Post
from influencer.orchestrator.engine import Engine
from influencer.orchestrator.lease import Busy, lease
from influencer.orchestrator.scheduler import Scheduler
from influencer.providers.base import Job, PostResult
from influencer.providers.local_motion import LocalMotion
from influencer.providers.mock import MockImage, MockSocial
from influencer.publishing.media import probe


def rows(app, model, *where):
    with app.db.session() as s:
        return list(s.scalars(select(model).where(*where).order_by(model.id if hasattr(model, "id") else None)))


def only(app, fmt, n=1):
    app.settings.agent.production.formats = [fmt]
    app.settings.agent.production.max_per_cycle = n


def step(run, name): return next(s for s in run.steps if s["step"] == name)


@pytest.mark.parametrize("fmt, media", [("image", 1), ("carousel", 3), ("reel", 1)])
def test_idea_to_published(app, clock, fmt, media):
    only(app, fmt)
    e = Engine(app)
    assert e.run("daily_cycle").status == "ok"
    c = rows(app, Content)[0]
    assert c.status == "scheduled" and len(c.media) == media
    if fmt == "reel":
        p = probe(app.settings.root / c.media[0])
        assert (p["width"], p["height"], p["vcodec"], p["acodec"]) == (1080, 1920, "h264", "aac") and 9.5 < p["seconds"] < 10.5
    clock.advance(days=2)
    assert e.run("publish_queue").status == "ok"
    ps = rows(app, Post)
    assert {p.status for p in ps} == {"published"} and all(p.remote_id for p in ps)
    assert {p.platform for p in ps} == ({"instagram", "facebook"} if fmt == "image" else {"instagram", "facebook", "tiktok"})
    assert rows(app, Content)[0].status == "published"


def test_backlog_stops_overproduction(app):
    e = Engine(app)
    only(app, "image", 3)
    e.run("daily_cycle")
    n = len(rows(app, Content))
    e.run("daily_cycle")
    assert n == 2 == len(rows(app, Content))


def test_visual_qc_failure_retries_with_feedback_then_cancels(app):
    only(app, "image")
    app.llm.overrides[VisualQCOut] = lambda d: {"identity_match": 4, "anatomy": 9, "realism": 9, "composition": 9, "artifacts": 9, "outfit": 9,
                                                "issues": ["wajah beda"], "fix_instructions": "keep oval face"}
    Engine(app).run("daily_cycle")
    a = rows(app, Asset)
    assert [x.status for x in a] == ["rejected"] * 3 and "keep oval face" in a[1].prompt
    assert rows(app, Content)[0].status == "cancelled" and not rows(app, Post)


def test_unsafe_content_never_scheduled(app):
    only(app, "image")
    app.llm.overrides[ContentQCOut] = lambda d: {"hook": 9, "coherence": 9, "relevance": 9, "brand": 9, "caption": 9, "unsafe": True, "issues": ["klaim palsu"]}
    Engine(app).run("daily_cycle")
    assert rows(app, Content)[0].status == "cancelled" and not rows(app, Post)


def test_provider_fallback_and_circuit_breaker(app):
    only(app, "image", 3)
    bad, good = MockImage("rusak", fail_first=999), MockImage("cadangan", 0.02)
    app.router.pools["image"] = [bad, good]
    Engine(app).run("daily_cycle")
    assert {a.provider for a in rows(app, Asset)} == {"cadangan"}
    assert bad.calls == 3        # breaker terbuka setelah 3 kegagalan; konten kedua tidak mencobanya lagi
    assert sum(x.amount for x in rows(app, LedgerEntry, LedgerEntry.provider == "rusak", LedgerEntry.status != "released")) == 0


def test_budget_downgrades_reel_then_defers(app, clock):
    only(app, "reel")
    app.settings.budget.daily_by_category["image"] = 0.06
    e = Engine(app)
    e.run("daily_cycle")
    assert rows(app, Content)[0].format == "image" and rows(app, Content)[0].status == "scheduled"
    assert rows(app, Decision, Decision.kind == "format")
    only(app, "image")
    app.settings.agent.production.buffer_days = 3
    run = e.run("daily_cycle")
    assert "ditunda (anggaran)" in step(run, "produksi")["result"].values()
    clock.advance(days=1)
    e.run("daily_cycle")
    assert rows(app, Content)[1].status == "scheduled"     # dilanjutkan besok, bukan dibuang


def test_expensive_video_falls_back_to_free_motion(app):
    only(app, "reel")
    app.settings.budget.max_video_cost = 0.01
    app.router.pools["video"].append(LocalMotion("ultrafast"))
    Engine(app).run("daily_cycle")
    assert {a.provider for a in rows(app, Asset, Asset.kind == "video")} == {"local_motion"}


def test_paid_job_is_resumed_not_repurchased(app):
    only(app, "image")

    class Slow(MockImage):
        ready = False
        def generate_image(self, req):
            self.pix = super().generate_image(req).data
            return Job("job-1", "running")
        def check_status(self, jid):
            return Job(jid, "done", data=self.pix) if self.ready else Job(jid, "running")
    p = Slow("lambat")
    app.router.pools["image"] = [p]
    app.settings.agent.production.buffer_days = 1       # stok satu konten saja
    e = Engine(app)
    e.run("daily_cycle")
    assert rows(app, Asset)[0].status == "pending" and rows(app, Content)[0].status == "briefed"
    p.ready = True
    e.run("daily_cycle")
    assert p.calls == 1 and rows(app, Content)[0].status == "scheduled"


# --- keamanan publikasi ---------------------------------------------------

class Spy(MockSocial):
    def __init__(self, clock, effect, status=None):
        super().__init__("instagram", clock)
        self.effect, self.result, self.sent = effect, status, 0
    def publish_post(self, req, mark):
        mark("h1")
        self.sent += 1
        return self.effect()
    publish_video = publish_post
    def get_post_status(self, handle, caption=""): return self.result


def ready_post(app, clock, effect, status=None):
    only(app, "image")
    for n in ("facebook", "tiktok"):
        app.settings.platforms[n].enabled = False
    spy = app.social["instagram"] = Spy(clock, effect, status)
    e = Engine(app)
    e.run("daily_cycle")
    clock.advance(days=2)
    return e, spy


def raiser(e):
    def f(): raise e
    return f


@pytest.mark.parametrize("error", [OutcomeUnknown("putus"), ProviderError("cek status gagal", retryable=True), RuntimeError("bug")])
def test_uncertain_outcome_never_published_twice(app, clock, error):
    e, spy = ready_post(app, clock, raiser(error), PostResult("unknown"))
    for _ in range(4):
        e.run("publish_queue")
        clock.advance(hours=3)
    assert spy.sent == 1 and rows(app, Post)[0].status == "unknown"
    spy.result = PostResult("published", "m1", "https://ig/1")
    e.run("publish_queue")
    p = rows(app, Post)[0]
    assert (p.status, p.remote_id, spy.sent) == ("published", "m1", 1)


def test_definite_rejection_retries_with_limit(app, clock):
    err = ProviderError("429", retryable=True)
    err.rejected = True
    e, spy = ready_post(app, clock, raiser(err))
    for _ in range(6):
        e.run("publish_queue")
        clock.advance(hours=3)
    assert spy.sent == 3 and rows(app, Post)[0].status == "failed" and rows(app, Content)[0].status == "failed"


def test_crash_before_publish_is_retried(app, clock):
    e, spy = ready_post(app, clock, lambda: PostResult("published", "m", "u"))
    with app.db.session() as s:
        s.get(Post, 1).status = "publishing"        # proses mati sebelum mark()
    e.run("publish_queue")
    assert spy.sent == 1 and rows(app, Post)[0].status == "published"


def test_draft_is_not_reported_as_published(app, clock):
    e, spy = ready_post(app, clock, lambda: PostResult("awaiting_human"), PostResult("awaiting_human"))
    e.run("publish_queue")
    assert rows(app, Content)[0].status == "awaiting_human" and rows(app, Post)[0].published_at is None


def test_missing_disclosure_blocks_publish(app, clock):
    e, spy = ready_post(app, clock, lambda: PostResult("published", "m", "u"))
    with app.db.session() as s:
        s.get(Content, 1).captions = {"instagram": "tanpa keterangan"}
    e.run("publish_queue")
    assert spy.sent == 0 and "persona AI" in rows(app, Post)[0].error


def test_kill_switch_stops_publish_and_resume_continues(app, clock):
    e, spy = ready_post(app, clock, lambda: PostResult("published", "m", "u"))
    app.kill.engage("stop")
    with pytest.raises(KillSwitchActive):
        e.run("publish_queue")
    assert spy.sent == 0
    app.kill.release()
    e.run("publish_queue")
    assert spy.sent == 1


def test_live_requires_owner_switch(app, clock):
    e, spy = ready_post(app, clock, lambda: PostResult("published", "m", "u"))
    app.settings.agent.mode = "live"
    assert e.run("publish_queue").status == "failed" and spy.sent == 0
    app.settings.agent.autonomy.publishing_enabled = True
    e.run("publish_queue")
    assert spy.sent == 1


# --- orkestrasi & belajar -------------------------------------------------

def test_single_runner(app, clock):
    with lease(app), pytest.raises(Busy):
        Engine(app).run("publish_queue")
    Engine(app).run("publish_queue")
    ctx = lease(app)
    ctx.__enter__()
    clock.advance(hours=3)      # proses mati: lease kedaluwarsa
    Engine(app).run("publish_queue")


def test_scheduler_runs_missed_job_once(app, clock):
    only(app, "image")
    s = Scheduler(Engine(app))
    assert s.tick() == {}
    clock.advance(days=3)
    assert s.tick()["daily_cycle"] == "ok" and "daily_cycle" not in s.tick()


def test_bad_llm_ideas_trigger_new_research(app):
    app.llm.overrides[IdeasOut] = lambda d: {"ideas": [{"title": "x", "hook": "", "angle": "", "pillar": "Pilar karangan", "format": "image", "trend": ""}]}
    e = Engine(app)
    e.run("daily_cycle")
    assert not rows(app, Content)
    assert step(e.run("daily_cycle"), "nilai situasi")["result"]["research_needed"] is True


def test_learns_hidden_audience_preference_over_weeks(app, clock):
    """Tanpa instruksi manusia: 24 hari, audiens tiruan diam-diam menyukai pilar kedua."""
    only(app, "image")
    app.settings.agent.production.formats = ["image", "carousel"]
    s, end = Scheduler(Engine(app)), clock.now() + timedelta(days=24)
    while clock.now() < end:
        s.tick()
        clock.advance(hours=2)
    a, b, c = (app.pillar_weights()[p] for p in app.identity.pillars)
    assert b > 0.45 and b > a and c == min(a, b, c) and c > 0.05
    assert app.scoring_weights() != app.settings.agent.decision.weights
    assert len(rows(app, Post, Post.status == "published")) >= 30
    ex = rows(app, Experiment)
    assert ex[0].status == "concluded" and ex[0].result["n_a"] >= 5
    assert app.budget.summary()["hari_ini"] <= 10
    again = build(app.settings.root, "mock", clock)     # memori lintas sesi
    assert again.pillar_weights() == app.pillar_weights()
