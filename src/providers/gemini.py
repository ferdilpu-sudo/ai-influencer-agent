"""Google Gemini lewat Interactions API (POST/GET /v1beta/interactions).

Bentuk request/response diambil dari SDK resmi google-genai 3.12.0.
"""
from __future__ import annotations

import base64
import mimetypes
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from ..agent.errors import NotConfigured, ProviderError
from .base import ImageProvider, ImageRequest, Job, VideoProvider, VideoRequest
from .http import Http

BASE = "https://generativelanguage.googleapis.com/v1beta/interactions"
RUNNING = {"in_progress", "queued"}


def image_part(path: Path) -> dict:
    return {"type": "image", "mime_type": mimetypes.guess_type(path.name)[0] or "image/jpeg",
            "data": base64.b64encode(path.read_bytes()).decode()}


class _Interactions:
    kind: str
    http: Http

    def _headers(self) -> dict[str, str]:
        key = os.environ.get("GEMINI_API_KEY")
        if not key:
            raise NotConfigured("GEMINI_API_KEY belum diisi")
        return {"x-goog-api-key": key}

    def _create(self, body: dict[str, Any]) -> Job:
        return self._parse(self.http.json("POST", BASE, headers=self._headers(), json=body))

    def check_status(self, job_id: str) -> Job:
        return self._parse(self.http.json("GET", f"{BASE}/{job_id}", headers=self._headers()))

    def _parse(self, r: dict[str, Any]) -> Job:
        jid, status = r.get("id") or "", r.get("status")
        if status in RUNNING:
            if not jid:
                raise ProviderError("Gemini tidak mengembalikan id untuk pekerjaan latar")
            return Job(jid, "running")
        if status != "completed":
            errs = r.get("errors") or [s.get("error") for s in r.get("steps") or [] if s.get("error")]
            return Job(jid, "failed", error=f"status={status} {errs}"[:500])
        for step in reversed(r.get("steps") or []):
            for part in step.get("content") or [] if step.get("type") == "model_output" else []:
                if part.get("type") == self.kind and (part.get("data") or part.get("uri")):
                    data = base64.b64decode(part["data"]) if part.get("data") else None
                    return Job(jid, "done", data=data, uri=part.get("uri"))
        return Job(jid, "failed", error=f"tidak ada {self.kind} di output (kemungkinan diblokir filter)")

    def retrieve_result(self, job: Job, dest: Path) -> Path:
        data = job.data
        if data is None:
            host = urlparse(job.uri or "").hostname or ""
            if not host.endswith(".googleapis.com"):   # kunci API jangan bocor ke host lain
                raise ProviderError(f"host unduhan tidak dikenal: {host}")
            data = self.http.send("GET", job.uri, headers=self._headers(), follow_redirects=True).content
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return dest


class GeminiImage(_Interactions, ImageProvider):
    kind = "image"
    capabilities = {"references": 6, "aspect_ratios": ["1:1", "4:5", "9:16", "16:9"], "async": False}

    def __init__(self, http: Http, model: str, image_size: str, price_per_image: float):
        self.http, self.model, self.size, self.price = http, model, image_size, price_per_image
        self.key = f"gemini:{model}"

    def estimate(self, req: ImageRequest) -> float:
        return self.price

    def generate_image(self, req: ImageRequest) -> Job:
        parts: list[dict] = [image_part(p) for p in req.references[:self.capabilities["references"]]]
        return self._create({
            "model": self.model, "input": [*parts, {"type": "text", "text": req.prompt}],
            "response_format": {"type": "image", "aspect_ratio": req.aspect_ratio, "image_size": self.size}})


class GeminiOmniVideo(_Interactions, VideoProvider):
    kind = "video"
    capabilities = {"seconds": (3, 10), "aspect_ratios": ["9:16", "16:9"], "async": True, "audio": True}

    def __init__(self, http: Http, model: str, resolution: str, price_per_second: float):
        self.http, self.model, self.resolution, self.price = http, model, resolution, price_per_second
        self.key = f"gemini_omni:{model}"

    def estimate(self, req: VideoRequest) -> float:
        return self.price * req.seconds

    def _video(self, req: VideoRequest, task: str) -> Job:
        parts = [image_part(req.image)] if req.image else []
        return self._create({
            "model": self.model, "background": True, "input": [*parts, {"type": "text", "text": req.prompt}],
            "generation_config": {"video_config": {"task": task}},
            "response_format": {"type": "video", "aspect_ratio": req.aspect_ratio, "duration": f"{req.seconds}s",
                                "resolution": self.resolution, "delivery": "uri"}})

    def generate_video(self, req: VideoRequest) -> Job:
        return self._video(req, "text_to_video")

    def image_to_video(self, req: VideoRequest) -> Job:
        if req.image is None:
            raise ValueError("image_to_video butuh gambar")
        return self._video(req, "image_to_video")
