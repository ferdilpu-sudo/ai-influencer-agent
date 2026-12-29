"""Kontrak data antar skill. Dipakai sebagai structured output Claude."""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator

Score = Annotated[float, BeforeValidator(lambda v: min(10.0, max(0.0, float(v))))]  # skala 0-10
Fmt = Literal["image", "carousel", "reel"]


class Trend(BaseModel):
    topic: str
    why_relevant: str
    opportunity_score: Score
    fits_identity: bool
    source_url: str


class ResearchOut(BaseModel):
    trends: list[Trend]
    audience_insights: list[str]
    competitor_observations: list[str]
    content_gaps: list[str]
    hashtags: list[str]


class PillarPlan(BaseModel):
    name: str
    description: str


class ExperimentPlan(BaseModel):
    variable: str
    arm_a: str
    arm_b: str
    hypothesis: str


class StrategyOut(BaseModel):
    summary: str
    target_audience: str
    pillars: list[PillarPlan]
    weekly_plan: list[str]
    experiments: list[ExperimentPlan]


class IdeaDraft(BaseModel):
    title: str
    hook: str
    angle: str
    pillar: str
    format: Fmt
    trend: str


class IdeasOut(BaseModel):
    ideas: list[IdeaDraft]


class IdeaScore(BaseModel):
    index: int
    audience_relevance: Score
    engagement_potential: Score
    creative_originality: Score
    trend_relevance: Score
    comment: str


class IdeaScoresOut(BaseModel):
    scores: list[IdeaScore]


class PersonalityVerdict(BaseModel):
    index: int
    brand_consistency: Score
    veto: bool
    reason: str


class PersonalityOut(BaseModel):
    verdicts: list[PersonalityVerdict]


class Shot(BaseModel):
    scene: str
    pose_expression: str
    outfit: str
    location: str
    lighting: str
    camera: str
    motion: str
    audio: str


class BriefOut(BaseModel):
    concept: str
    story: str
    hook: str
    shots: list[Shot]


class PlatformCaption(BaseModel):
    platform: Literal["instagram", "facebook", "tiktok"]
    caption: str
    hashtags: list[str]


class CaptionsOut(BaseModel):
    captions: list[PlatformCaption]


class VisualQCOut(BaseModel):
    identity_match: Score
    anatomy: Score
    realism: Score
    composition: Score
    artifacts: Score
    outfit: Score
    issues: list[str]
    fix_instructions: str


class ContentQCOut(BaseModel):
    hook: Score
    coherence: Score
    relevance: Score
    brand: Score
    caption: Score
    unsafe: bool
    issues: list[str]


class LearningOut(BaseModel):
    summary: str
    winning_patterns: list[str]
    losing_patterns: list[str]
    audience_insights: list[str]
    recommendations: list[str]
