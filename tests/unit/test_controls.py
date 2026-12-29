import threading

import pytest

from influencer.agent.app import build
from influencer.agent.config import load_settings
from influencer.agent.errors import BudgetExceeded, KillSwitchActive, NotConfigured
from influencer.monitoring.log import redact
from influencer.publishing import captions
from influencer.publishing.scheduling import next_slot
from tests.conftest import edit


def test_budget_limits_and_release(app):
    b = app.budget
    with pytest.raises(BudgetExceeded, match="per image"):
        b.reserve("image", "x", 0.21)
    e = b.reserve("llm", "x", 3.9)
    with pytest.raises(BudgetExceeded, match="harian llm"):
        b.reserve("llm", "x", 0.2)
    b.settle(e, 0.5)
    b.release(b.reserve("llm", "x", 3.4))
    assert b.remaining("llm") == pytest.approx(3.5) and b.remaining("total") == pytest.approx(9.5)


def test_budget_resets_daily_but_not_monthly(app, clock):
    app.settings.budget.monthly_limit = 5
    app.budget.reserve("llm", "x", 4)
    clock.advance(days=1)
    with pytest.raises(BudgetExceeded, match="bulanan"):
        app.budget.reserve("llm", "x", 2)
    app.budget.reserve("llm", "x", 1)


def test_budget_is_atomic_across_threads(app):
    ok, no = [], []

    def go():
        try:
            ok.append(app.budget.reserve("llm", "x", 1.0))
        except BudgetExceeded:
            no.append(1)
    ts = [threading.Thread(target=go) for _ in range(12)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert (len(ok), len(no)) == (4, 8)


def test_kill_switch_blocks_spending(app, monkeypatch):
    app.kill.engage("tes")
    with pytest.raises(KillSwitchActive):
        app.budget.reserve("llm", "x", 0.01)
    app.kill.release()
    app.budget.reserve("llm", "x", 0.01)
    monkeypatch.setenv("KILL_SWITCH", "true")
    assert app.kill.active()


def test_database_refuses_other_mode(project, clock, monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/sama.db")
    build(project, "mock", clock)
    edit(project / "identity/character_profile.md", "approved: false", "approved: true")
    (project / "storage/references/a.jpg").write_bytes(b"x")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    with pytest.raises(NotConfigured, match="milik mode 'mock'"):
        build(project, "dry_run", clock)


def test_paid_modes_need_approved_identity_and_references(project, clock):
    with pytest.raises(NotConfigured, match="belum disetujui"):
        build(project, "live", clock)
    edit(project / "identity/character_profile.md", "approved: false", "approved: true")
    with pytest.raises(NotConfigured, match="foto referensi"):
        build(project, "live", clock)


def test_minor_character_refused(project, clock):
    edit(project / "identity/character_profile.md", "age: 25", "age: 16")
    with pytest.raises(NotConfigured, match="18"):
        build(project, "mock", clock)


def test_config_typo_and_bad_weights_rejected(project):
    edit(project / "config/budget.yaml", "daily_limit", "dayly_limit")
    with pytest.raises(ValueError):
        load_settings(project)
    edit(project / "config/budget.yaml", "dayly_limit", "daily_limit")
    edit(project / "config/agent.yaml", "audience_relevance: 0.25", "audience_relevance: 0.9")
    with pytest.raises(ValueError, match="berjumlah"):
        load_settings(project)


def test_memory_is_versioned_and_survives_restart(project, clock):
    a = build(project, "mock", clock)
    a.memory.put("strategic", "x", {"v": 1})
    assert a.memory.put("strategic", "x", {"v": 2}) == 2
    assert build(project, "mock", clock).memory.get("strategic", "x") == {"v": 2}


def test_disclosure_always_survives(app):
    p, q = app.settings.platforms["tiktok"], app.settings.quality
    t = captions.compose("kata " * 1000, ["#a", "b c", "#AIInfluencer", "#d", "#e", "#f", "#g"], p, q)
    assert q.disclosure.text in t and "#AIInfluencer" in t and not captions.check(t, p, q)
    assert "keterangan persona AI hilang" in captions.check("halo", p, q)
    assert captions.check(captions.compose("ini pasti untung", [], p, q), p, q) == ["frasa terlarang: pasti untung"]


def test_slots_respect_daily_limit(clock):
    a = next_slot(clock.now(), "Asia/Jakarta", [12, 19], [], 1)
    b = next_slot(clock.now(), "Asia/Jakarta", [12, 19], [a], 1)
    c = next_slot(clock.now(), "Asia/Jakarta", [12, 19], [a], 2)
    assert a.hour == 5 and (b - a).days == 1 and (c - a).total_seconds() == 7 * 3600


def test_redaction(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "rahasia123")
    assert "rahasia" not in redact("x rahasia123 access_token=abc") and "abc" not in redact("?access_token=abc&x=1")
