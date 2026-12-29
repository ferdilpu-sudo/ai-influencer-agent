from __future__ import annotations

from typing import Any

import httpx2 as httpx

from ..agent.errors import NotConfigured, OutcomeUnknown, ProviderError
from ..monitoring.log import redact

RETRY_STATUS = {429, 500, 502, 503, 504}


def _reject(e, once_only: bool):
    e.rejected = once_only
    return e


class Http:
    """GET diulang otomatis. Penulisan (POST) TIDAK PERNAH diulang di sini."""

    def __init__(self, clock, client: httpx.Client | None = None, retries: int = 2):
        self.clock, self.retries = clock, retries
        self.client = client or httpx.Client(timeout=httpx.Timeout(300, connect=20))

    def send(self, method: str, url: str, *, once_only: bool = False, **kw) -> httpx.Response:
        """once_only=True: langkah tak terbatalkan; 5xx dan putus koneksi menjadi OutcomeUnknown."""
        attempts = self.retries + 1 if method == "GET" else 1
        for i in range(attempts):
            last = i == attempts - 1
            try:
                r = self.client.request(method, url, **kw)
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:   # belum terkirim
                if last:
                    raise _reject(ProviderError(redact(f"{method} gagal tersambung: {e}"), retryable=True), once_only) from e
            except httpx.HTTPError as e:
                if last:
                    if once_only:
                        raise OutcomeUnknown(redact(f"{method} terputus setelah dikirim: {e}")) from e
                    raise ProviderError(redact(f"{method} gagal: {e}"), retryable=method == "GET") from e
            else:
                if r.status_code < 400:
                    return r
                msg = redact(f"HTTP {r.status_code}: {r.text[:600]}")
                if r.status_code == 401:
                    raise _reject(NotConfigured(f"Token ditolak. {msg}"), once_only)
                if r.status_code not in RETRY_STATUS:
                    raise _reject(ProviderError(msg), once_only)
                if last:
                    if once_only and r.status_code != 429:
                        raise OutcomeUnknown(msg)
                    raise _reject(ProviderError(msg, retryable=True), once_only)
            self.clock.sleep(2 ** i * 2)
        raise AssertionError("unreachable")

    def json(self, method: str, url: str, **kw) -> dict[str, Any]:
        r = self.send(method, url, **kw)
        try:
            return r.json()
        except ValueError as e:
            if kw.get("once_only"):
                raise OutcomeUnknown("Respons bukan JSON setelah langkah publikasi") from e
            raise ProviderError("Respons bukan JSON") from e
