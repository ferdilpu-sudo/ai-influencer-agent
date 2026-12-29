from __future__ import annotations

import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

import httpx2 as httpx
import pytest

from influencer.agent.app import build
from influencer.agent.clock import SimClock
from influencer.providers.http import Http

ROOT = Path(__file__).resolve().parents[1]
SECRETS = ["ANTHROPIC_API_KEY", "GEMINI_API_KEY", "INSTAGRAM_USER_ID", "INSTAGRAM_ACCESS_TOKEN", "FACEBOOK_PAGE_ID", "FACEBOOK_PAGE_ACCESS_TOKEN",
           "TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_ACCESS_TOKEN", "TIKTOK_REFRESH_TOKEN", "PUBLIC_ASSET_BASE_URL",
           "DATABASE_URL", "KILL_SWITCH", "INFLUENCER_MODE", "INFLUENCER_HOME"]


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for k in SECRETS:
        monkeypatch.delenv(k, raising=False)


@pytest.fixture
def project(tmp_path) -> Path:
    for d in ("skills", "config", "identity", "workflows"):
        shutil.copytree(ROOT / d, tmp_path / d)
    for d in ("references", "generated", "approved", "published"):
        (tmp_path / "storage" / d).mkdir(parents=True)
    return tmp_path


@pytest.fixture
def clock():
    return SimClock(datetime(2027, 1, 4, 0, 0, tzinfo=timezone.utc))


@pytest.fixture
def app(project, clock):
    return build(project, "mock", clock)


@pytest.fixture
def web(clock):
    """web(handler) -> (Http, daftar request yang terkirim)."""
    def make(handler):
        sent: list[httpx.Request] = []

        def record(req):
            sent.append(req)
            return handler(req)
        return Http(clock, httpx.Client(transport=httpx.MockTransport(record))), sent
    return make


def edit(path: Path, old: str, new: str) -> None:
    text = path.read_text("utf-8")
    assert old in text, old
    path.write_text(text.replace(old, new, 1), "utf-8")
