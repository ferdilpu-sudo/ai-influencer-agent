"""Konfigurasi tervalidasi. Salah ketik nama field langsung ditolak."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

import yaml
from dotenv import load_dotenv
from pydantic import BaseModel, ConfigDict, Field, model_validator

FACTORS = ("audience_relevance", "brand_consistency", "engagement_potential",
           "creative_originality", "trend_relevance", "production_feasibility")
Format = Literal["image", "carousel", "reel"]
Mode = Literal["mock", "dry_run", "live"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Autonomy(Strict):
    publishing_enabled: bool = False


class LLMConfig(Strict):
    model: str
    max_tokens: int = 16000
    default_effort: str = "medium"
    effort: dict[str, str] = {}
    input_price: float
    output_price: float
    cache_read_price: float
    cache_write_price: float
    web_search_price: float


class Research(Strict):
    max_age_hours: float = 24
    max_searches: int = 6
    competitors: list[str] = []


class Strategy(Strict):
    max_age_days: float = 7


class Production(Strict):
    posts_per_day: int = Field(1, ge=0)
    min_posts_per_day: int = Field(1, ge=0)
    max_posts_per_day: int = Field(3, ge=1)
    buffer_days: int = Field(2, ge=1)
    max_per_cycle: int = Field(3, ge=1)
    ideas_per_cycle: int = Field(6, ge=1, le=20)
    max_attempts: int = Field(3, ge=1)
    carousel_slides: int = Field(3, ge=2, le=10)
    reel_shots: int = Field(2, ge=1, le=6)
    shot_seconds: int = Field(5, ge=3, le=10)
    formats: list[Format]


class Decision(Strict):
    min_score: float
    min_brand_score: float
    duplicate_similarity: float
    weights: dict[str, float]

    @model_validator(mode="after")
    def _check(self):
        if set(self.weights) != set(FACTORS):
            raise ValueError(f"decision.weights harus berisi tepat: {FACTORS}")
        if abs(sum(self.weights.values()) - 1) > 1e-6 or min(self.weights.values()) < 0:
            raise ValueError("decision.weights harus tidak negatif dan berjumlah 1.0")
        return self


class Learning(Strict):
    maturity_hours: float = 48
    min_samples: int = 8
    learning_rate: float = Field(0.25, ge=0, le=1)
    exploration: float = Field(0.2, ge=0, le=1)
    experiment_min_per_arm: int = Field(5, ge=2)


class AgentConfig(Strict):
    mode: Mode = "mock"
    timezone: str = "Asia/Jakarta"
    autonomy: Autonomy
    llm: LLMConfig
    research: Research
    strategy: Strategy
    production: Production
    decision: Decision
    learning: Learning


class BudgetConfig(Strict):
    daily_limit: float = Field(ge=0)
    monthly_limit: float = Field(ge=0)
    daily_by_category: dict[Literal["llm", "image", "video"], float]
    max_image_cost: float
    max_video_cost: float
    retry_limit: int = Field(2, ge=0, le=10)
    provider_fallback_limit: int = Field(2, ge=0, le=10)


class PlatformConfig(Strict):
    enabled: bool = True
    formats: list[Format]
    posting_hours: list[int]
    max_posts_per_day: int
    caption_limit: int
    hashtag_limit: int
    options: dict[str, Any] = {}


class ImageQuality(Strict):
    min_width: int
    min_stddev: float


class VideoQuality(Strict):
    min_seconds: float
    max_seconds: float
    width: int
    height: int


class Disclosure(Strict):
    text: str = Field(min_length=3)
    hashtags: list[str] = []


class QualityConfig(Strict):
    visual: dict[str, float]
    content: dict[str, float]
    image: ImageQuality
    video: VideoQuality
    banned_phrases: list[str] = []
    disclosure: Disclosure


class ProviderSpec(Strict):
    name: str
    options: dict[str, Any] = {}


class Breaker(Strict):
    failures: int = 3
    cooldown_minutes: float = 60


class Polling(Strict):
    interval_seconds: float = 10
    timeout_seconds: float = 900


class ProvidersConfig(Strict):
    image: list[ProviderSpec]
    video: list[ProviderSpec]
    research: list[ProviderSpec]
    circuit_breaker: Breaker = Breaker()
    polling: Polling = Polling()


class Settings(Strict):
    root: Path
    agent: AgentConfig
    budget: BudgetConfig
    platforms: dict[Literal["instagram", "facebook", "tiktok"], PlatformConfig]
    quality: QualityConfig
    providers: ProvidersConfig

    @property
    def mode(self) -> str:
        return self.agent.mode

    @property
    def database_url(self) -> str:
        url = os.environ.get("DATABASE_URL", "").strip()
        if url:
            return url
        (self.root / "data").mkdir(exist_ok=True)
        # Database terpisah per mode: data tiruan tidak boleh mengajari agen live.
        return f"sqlite:///{self.root / 'data' / (self.mode + '.db')}"

    def enabled_platforms(self) -> dict[str, PlatformConfig]:
        return {k: v for k, v in self.platforms.items() if v.enabled}


def load_settings(root: str | Path | None = None, mode: str | None = None) -> Settings:
    root = Path(root or os.environ.get("INFLUENCER_HOME") or Path.cwd()).resolve()
    if not (root / "config" / "agent.yaml").exists():
        raise FileNotFoundError(f"config/agent.yaml tidak ada di {root}. Jalankan dari folder proyek atau set INFLUENCER_HOME.")
    load_dotenv(root / ".env")
    raw = {n: yaml.safe_load((root / "config" / f"{n}.yaml").read_text("utf-8"))
           for n in ("agent", "budget", "platforms", "quality", "providers")}
    chosen = mode or os.environ.get("INFLUENCER_MODE")
    if chosen:
        raw["agent"]["mode"] = chosen
    return Settings(root=root, **raw)
