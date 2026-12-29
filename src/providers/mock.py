"""Provider tiruan: deterministik, gratis, tanpa jaringan. Audiens tiruan punya selera tersembunyi
(`affinity`) sehingga loop pembelajaran benar-benar bisa diuji."""
from __future__ import annotations

import base64
import hashlib
import io
import json
import math
import random
from datetime import datetime
from typing import Any

from PIL import Image, ImageDraw

from ..agent import schemas as S
from ..agent.errors import ProviderError
from ..agent.llm import LLM
from .base import (ImageProvider, ImageRequest, Job, Metrics, PostResult, PublishRequest, ResearchProvider, SocialProvider, VideoRequest)
from .local_motion import LocalMotion


def rng_for(*parts: Any) -> random.Random:
    return random.Random(int(hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:16], 16))


class MockImage(ImageProvider):
    def __init__(self, key: str = "mock_image", price: float = 0.05, fail_first: int = 0):
        self.key, self.price, self.fail_first, self.calls = key, price, fail_first, 0

    def estimate(self, req): return self.price

    def generate_image(self, req: ImageRequest) -> Job:
        self.calls += 1
        if self.calls <= self.fail_first:
            raise ProviderError("mock: 503", retryable=True)
        r = rng_for(req.prompt, self.calls)
        w, h = {"9:16": (1080, 1920), "1:1": (1080, 1080)}.get(req.aspect_ratio, (1080, 1350))
        im = Image.new("RGB", (w, h), tuple(r.randrange(150, 235) for _ in range(3)))
        d = ImageDraw.Draw(im)
        for _ in range(14):
            x, y, s = r.randrange(w), r.randrange(h), r.randrange(80, 380)
            d.ellipse((x - s, y - s, x + s, y + s), fill=tuple(r.randrange(40, 220) for _ in range(3)))
        d.text((40, 40), "MOCK IMAGE", fill="black")
        buf = io.BytesIO()
        im.save(buf, "PNG")
        return Job(f"img{self.calls}", "done", data=buf.getvalue())

    def check_status(self, job_id): return Job(job_id, "failed", error="mock sinkron")


class MockVideo(LocalMotion):
    def __init__(self, key: str = "mock_video", price_per_second: float = 0.10):
        super().__init__("ultrafast")
        self.key, self.price = key, price_per_second

    def estimate(self, req: VideoRequest) -> float: return self.price * req.seconds


class MockResearch(ResearchProvider):
    key = "mock_research"
    def search_trends(self, niche, max_searches): return {"notes": f"[MOCK] tren {niche}", "sources": []}
    def search_competitors(self, handles, niche, max_searches): return {"notes": "[MOCK] kompetitor", "sources": []}
    def analyze_content(self, topic, max_searches): return {"notes": "[MOCK] analisis", "sources": []}


class MockSocial(SocialProvider):
    def __init__(self, platform: str, clock, affinity: dict[str, float] | None = None):
        self.platform, self.clock, self.affinity = platform, clock, affinity or {}

    def _publish(self, req: PublishRequest, mark) -> PostResult:
        mark("mock")
        meta = {"p": self.platform, "pillar": req.meta.get("pillar", ""), "f": req.format, "t": self.clock.now().isoformat(), "c": req.title}
        rid = "mock_" + base64.urlsafe_b64encode(json.dumps(meta).encode()).decode()
        return PostResult("published", rid, "mock://" + self.platform)

    publish_post = publish_video = _publish

    def get_post_status(self, handle, caption=""): return PostResult("unknown", detail="mock")

    def get_analytics(self, remote_id: str) -> Metrics:
        m = json.loads(base64.urlsafe_b64decode(remote_id[5:]))
        age = max(0.0, (self.clock.now() - datetime.fromisoformat(m["t"])).total_seconds() / 3600)
        r = rng_for(remote_id)
        q = self.affinity.get(m["pillar"], 1.0) * {"reel": 1.3, "carousel": 1.1}.get(m["f"], 1.0) * math.exp(r.gauss(0, 0.2))
        views = int(900 * q * (1 - math.exp(-age / 20)))
        likes = int(views * 0.06 * q ** 0.5)
        return Metrics(views, int(views * 0.8), likes, likes // 12, likes // 15, likes // 8, raw={"mock": True})

    def get_followers(self) -> int:
        return 1000 + int((self.clock.now() - datetime.fromisoformat("2027-01-01T00:00:00+00:00")).total_seconds() / 3600 * 0.7) % 10**6


SITUATIONS = ["kehabisan gula pagi hari", "hujan turun saat jemuran keluar", "menunggu MRT terakhir", "gelas retak kesayangan", "warung tutup lebih awal",
              "tetangga menyetel lagu lama", "biji kopi salah giling", "tersesat di gang sempit", "buku bekas berisi surat", "listrik padam sore hari",
              "payung tertukar", "sarapan seadanya", "taman yang baru dibuka", "meja kerja berantakan", "sepatu basah kuyup", "resep ibu lewat telepon",
              "kucing mampir di jendela", "uang receh terkumpul", "bangku favorit ditempati", "senja dari jembatan"]


class MockLLM(LLM):
    """Menghasilkan keluaran valid per skema. `overrides[Schema]` = fungsi(data) untuk skenario tes."""

    def __init__(self, budget=None, price: float = 0.01):
        self.budget, self.price, self.n, self.overrides, self.calls = budget, price, 0, {}, []

    def ask(self, skill, task, data, schema, images=None, content_id=None):
        self.n += 1
        self.calls.append((skill, schema.__name__))
        if self.budget:
            self.budget.settle(self.budget.reserve("llm", "mock_llm", self.price, skill, content_id))
        fn = self.overrides.get(schema) or getattr(self, "_" + schema.__name__)
        return schema.model_validate(fn(data))

    def _ResearchOut(self, d):
        return {"trends": [{"topic": "momen kecil sehari-hari", "why_relevant": "mudah dirasakan", "opportunity_score": 7,
                            "fits_identity": True, "source_url": ""}],
                "audience_insights": ["[MOCK] suka konten jujur"], "competitor_observations": [], "content_gaps": ["[MOCK] hidup hemat"], "hashtags": ["#mock"]}

    def _StrategyOut(self, d):
        return {"summary": "[MOCK] strategi", "target_audience": "20-32 tahun", "pillars": [{"name": p, "description": ""} for p in d["pillars"]],
                "weekly_plan": ["Senin: mock"], "experiments": [{"variable": "gaya hook", "arm_a": "hook berupa pertanyaan",
                                                                 "arm_b": "hook berupa pengakuan", "hypothesis": "pengakuan lebih menarik"}]}

    def _IdeasOut(self, d):
        r, out = rng_for("ideas", self.n), []
        for i in range(d["count"]):
            p, sit, tag = d["pillars"][i % len(d["pillars"])], r.choice(SITUATIONS), hashlib.md5(f"{self.n}-{i}".encode()).hexdigest()[:10]
            out.append({"title": f"{sit} {tag[:5]} {tag[5:]}", "hook": f"Ternyata {sit}...", "angle": f"{p}: {sit}",
                        "pillar": p, "format": r.choice(d["formats"]), "trend": ""})
        return {"ideas": out}

    def _IdeaScoresOut(self, d):
        r = rng_for("score", self.n)
        g = lambda: round(r.uniform(6, 9.5), 1)
        return {"scores": [{"index": i["index"], "audience_relevance": g(), "engagement_potential": g(), "creative_originality": g(),
                            "trend_relevance": g(), "comment": "mock"} for i in d["ideas"]]}

    def _PersonalityOut(self, d):
        return {"verdicts": [{"index": i["index"], "brand_consistency": 8, "veto": False, "reason": "mock"} for i in d["ideas"]]}

    def _BriefOut(self, d):
        shot = dict(scene="dapur kecil", pose_expression="tersenyum tipis", outfit="kemeja linen krem", location="Jakarta", lighting="cahaya jendela",
                    camera="setinggi mata", motion="menuang air pelan", audio="suara air")
        return {"concept": "[MOCK] konsep", "story": "[MOCK] cerita", "hook": d["idea"]["hook"],
                "shots": [{**shot, "scene": f"dapur kecil {i}"} for i in range(d["shot_count"])]}

    def _VisualQCOut(self, d):
        return {**{k: 9 for k in ("identity_match", "anatomy", "realism", "composition", "artifacts", "outfit")}, "issues": [], "fix_instructions": ""}

    def _CaptionsOut(self, d):
        return {"captions": [{"platform": p, "caption": f"{d['hook']} [MOCK] #{self.n}", "hashtags": ["#kopi", "#jakarta"]} for p in d["platforms"]]}

    def _ContentQCOut(self, d):
        return {"hook": 8, "coherence": 8, "relevance": 8, "brand": 8, "caption": 8, "unsafe": False, "issues": []}

    def _LearningOut(self, d):
        return {"summary": "[MOCK] ringkasan", "winning_patterns": [], "losing_patterns": [], "audience_insights": [], "recommendations": []}
