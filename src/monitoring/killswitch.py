from __future__ import annotations

import os
from pathlib import Path

from ..agent.errors import KillSwitchActive


class KillSwitch:
    """Berkas, bukan baris DB: tetap bekerja saat database mati, dan bisa dibuat dengan `touch`."""

    def __init__(self, root: Path):
        self.path = root / "data" / "KILL_SWITCH"

    def active(self) -> bool:
        return self.path.exists() or os.environ.get("KILL_SWITCH", "").strip().lower() in {"1", "true", "yes", "on"}

    def ensure_running(self) -> None:
        if self.active():
            raise KillSwitchActive("Kill switch aktif: semua operasi dihentikan. Lanjutkan dengan `influencer resume`.")

    def engage(self, reason: str) -> None:
        self.path.parent.mkdir(exist_ok=True)
        self.path.write_text(reason or "manual", "utf-8")

    def release(self) -> None:
        self.path.unlink(missing_ok=True)
