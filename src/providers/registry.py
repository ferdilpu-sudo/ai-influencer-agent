from __future__ import annotations

from ..agent.config import Settings
from ..agent.errors import NotConfigured
from .claude_web import ClaudeWebResearch
from .gemini import GeminiImage, GeminiOmniVideo
from .http import Http
from .local_motion import LocalMotion
from .meta import Facebook, Instagram
from .mock import MockImage, MockResearch, MockSocial, MockVideo
from .tiktok import TikTok

IMAGE = {"gemini": lambda http, o: GeminiImage(http, **o), "mock": lambda http, o: MockImage(**o)}
VIDEO = {"gemini_omni": lambda http, o: GeminiOmniVideo(http, **o), "local_motion": lambda http, o: LocalMotion(**o),
         "mock": lambda http, o: MockVideo(**o)}


def _pick(table: dict, name: str, kind: str):
    if name not in table:
        raise NotConfigured(f"provider {kind} '{name}' tidak dikenal; pilihan: {sorted(table)}")
    return table[name]


def media(settings: Settings, http: Http):
    if settings.mode == "mock":
        return [MockImage()], [MockVideo()]
    p = settings.providers
    return ([_pick(IMAGE, x.name, "image")(http, x.options) for x in p.image],
            [_pick(VIDEO, x.name, "video")(http, x.options) for x in p.video])


def research(settings: Settings, llm):
    if settings.mode == "mock":
        return [MockResearch()]
    return [_pick({"claude_web": lambda: ClaudeWebResearch(llm), "mock": MockResearch}, x.name, "research")() for x in settings.providers.research]


def social(settings: Settings, http: Http, clock, pillars: list[str]) -> dict:
    out = {}
    for name, cfg in settings.enabled_platforms().items():
        if settings.mode != "live":
            out[name] = MockSocial(name, clock, {p: a for p, a in zip(pillars, (1.0, 1.9, 0.6))})
        elif name == "tiktok":
            out[name] = TikTok(http, settings.root / "data" / "secrets" / "tiktok_token.json", **cfg.options)
        else:
            out[name] = {"instagram": Instagram, "facebook": Facebook}[name](http, **cfg.options)
    return out
