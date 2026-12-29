"""Menyediakan URL publik untuk API yang mengambil gambar lewat URL."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from ..agent.errors import InfluencerError, NotConfigured, ProviderError


class PublicFolder:
    def __init__(self, folder: Path, http):
        self.folder, self.http = folder, http

    def expose(self, files: list[Path]) -> list[str]:
        base = os.environ.get("PUBLIC_ASSET_BASE_URL", "").strip().rstrip("/")
        if not base.startswith("https://"):
            raise NotConfigured("PUBLIC_ASSET_BASE_URL (https) belum diisi")
        urls = []
        for f in files:
            shutil.copy2(f, self.folder / f.name)
            url = f"{base}/{f.name}"
            try:
                r = self.http.send("GET", url)
            except InfluencerError as e:
                raise ProviderError(f"Aset tidak bisa diakses publik di {url}: {e}") from e
            if len(r.content) != f.stat().st_size:
                raise ProviderError(f"{url} tidak menyajikan berkas yang benar; periksa server aset")
            urls.append(url)
        return urls
