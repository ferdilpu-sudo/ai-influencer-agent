"""Jalan hanya bila TEST_POSTGRES_URL diisi, karena menghapus seluruh tabel di database itu."""
import os
import threading

import pytest

from influencer.agent.app import build
from influencer.agent.errors import BudgetExceeded
from influencer.database.models import Base
from influencer.orchestrator.engine import Engine

URL = os.environ.get("TEST_POSTGRES_URL")


@pytest.mark.skipif(not URL, reason="TEST_POSTGRES_URL kosong")
def test_full_cycle_on_postgres(project, clock, monkeypatch):
    from sqlalchemy import create_engine
    Base.metadata.drop_all(create_engine(URL))
    monkeypatch.setenv("DATABASE_URL", URL)
    app = build(project, "mock", clock)
    app.settings.agent.production.formats = ["image"]
    e = Engine(app)
    assert e.run("daily_cycle").status == "ok"
    clock.advance(days=3)
    assert e.run("publish_queue").status == "ok"
    clock.advance(days=3)
    assert e.run("analytics_cycle").status == "ok"
    ok = []

    def go():
        try:
            ok.append(app.budget.reserve("video", "x", 1.0))
        except BudgetExceeded:
            pass
    ts = [threading.Thread(target=go) for _ in range(12)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert len(ok) == 5
