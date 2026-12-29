"""Log JSON terstruktur ke stderr dan data/agent.log, dengan penyamaran rahasia."""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

SECRET_ENV = ("ANTHROPIC_API_KEY", "GEMINI_API_KEY", "INSTAGRAM_ACCESS_TOKEN", "FACEBOOK_PAGE_ACCESS_TOKEN",
              "TIKTOK_CLIENT_SECRET", "TIKTOK_ACCESS_TOKEN", "TIKTOK_REFRESH_TOKEN", "DATABASE_URL")
_TOKEN_RE = re.compile(r"(access_token|refresh_token|client_secret|key)=[^&\s\"']+")


def redact(text: str) -> str:
    for name in SECRET_ENV:
        value = os.environ.get(name)
        if value and len(value) > 6:
            text = text.replace(value, f"<{name}>")
    return _TOKEN_RE.sub(r"\1=<redacted>", text)


class JsonFormatter(logging.Formatter):
    def format(self, r: logging.LogRecord) -> str:
        data = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "level": r.levelname, "event": r.getMessage()}
        data.update(getattr(r, "data", {}))
        if r.exc_info:
            data["exc"] = self.formatException(r.exc_info)
        return redact(json.dumps(data, ensure_ascii=False, default=str))


def setup(root: Path, verbose: bool = True) -> None:
    log = logging.getLogger("influencer")
    for h in list(log.handlers):
        log.removeHandler(h)
        h.close()
    log.setLevel(logging.INFO)
    log.propagate = False
    (root / "data").mkdir(exist_ok=True)
    handlers: list[logging.Handler] = [RotatingFileHandler(root / "data" / "agent.log", maxBytes=5_000_000, backupCount=5)]
    if verbose:
        handlers.append(logging.StreamHandler())
    for h in handlers:
        h.setFormatter(JsonFormatter())
        log.addHandler(h)


def event(name: str, level: int = logging.INFO, **data) -> None:
    logging.getLogger("influencer").log(level, name, extra={"data": data})
