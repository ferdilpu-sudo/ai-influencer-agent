"""`influencer doctor`: apa yang siap, apa yang belum, tanpa mengklaim yang belum diuji."""
from __future__ import annotations

import os
import shutil

from ..agent.config import load_settings
from ..agent.identity import load_identity
from ..agent.skills import SkillRegistry

KEYS = {"instagram": ["INSTAGRAM_USER_ID", "INSTAGRAM_ACCESS_TOKEN"], "facebook": ["FACEBOOK_PAGE_ID", "FACEBOOK_PAGE_ACCESS_TOKEN"],
        "tiktok": ["TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET", "TIKTOK_ACCESS_TOKEN", "TIKTOK_REFRESH_TOKEN"]}


def report(root, mode, online: bool = False) -> list[tuple[str, bool, str]]:
    s = load_settings(root, mode)
    out: list[tuple[str, bool, str]] = []
    add = lambda n, ok, d="": out.append((n, bool(ok), d))
    add("konfigurasi", True, f"mode {s.mode}")
    add("skill", True, f"{len(SkillRegistry(s.root / 'skills').skills)} dimuat")
    ident = load_identity(s.root)
    add("ffmpeg & ffprobe", shutil.which("ffmpeg") and shutil.which("ffprobe"))
    if s.mode == "mock":
        add("identitas", True, f"{ident.name} (contoh)" if not ident.approved else ident.name)
        return out
    add("identitas disetujui", ident.approved, "" if ident.approved else "set approved: true setelah ditinjau")
    add("foto referensi", ident.references, f"{len(ident.references)} berkas (disarankan 3-6)")
    add("ANTHROPIC_API_KEY", os.environ.get("ANTHROPIC_API_KEY"), "boleh kosong bila memakai `ant auth login`")
    add("GEMINI_API_KEY", os.environ.get("GEMINI_API_KEY"))
    if s.mode == "live":
        add("publikasi otomatis diizinkan", s.agent.autonomy.publishing_enabled, "config/agent.yaml")
        add("PUBLIC_ASSET_BASE_URL", os.environ.get("PUBLIC_ASSET_BASE_URL", "").startswith("https://"))
        for p in s.enabled_platforms():
            missing = [k for k in KEYS[p] if not os.environ.get(k)]
            add(f"kredensial {p}", not missing, ("kurang: " + ", ".join(missing)) if missing else "terisi (belum diuji)")
    if online:
        from ..agent.app import App
        app = App(s)
        for p, provider in app.social.items():
            try:
                add(f"uji baca {p}", True, provider.self_check())
            except Exception as e:
                add(f"uji baca {p}", False, str(e)[:200])
    return out
