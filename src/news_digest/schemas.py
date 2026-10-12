from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

JSONDict = dict[str, Any]
JsonDict = dict[str, Any]


def clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


class FeedConfig(BaseModel):
    id: str
    name: str
    url: HttpUrl
    source_tier: int = Field(ge=1, le=3)
    category: str = "secondary"

    @property
    def url_str(self) -> str:
        return str(self.url)


class Article(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    id: str
    title: str
    url: str
    source_id: str
    source_name: str
    source_tier: int = Field(ge=1, le=3)
    published_at: datetime | None = None
    summary_text: str | None = None
    raw_excerpt: str | None = None
    image_url: str | None = None
    tags: list[str] = Field(default_factory=list)


class Claim(BaseModel):
    text: str
    article_ids: list[str] = Field(default_factory=list)
    support_level: str
    confidence: float = Field(ge=0.0, le=1.0)
    risk_score: float = Field(default=0.5, ge=0.0, le=1.0)
    risk_label: str = "Medium"
    sources_checked: int = Field(default=1, ge=1)
    corroborating_sources: int = Field(default=0, ge=0)
    unverified: bool
    notes: str


class DigestStory(BaseModel):
    title: str
    why_it_matters: str
    bullets: list[str] = Field(default_factory=list)
    category: str
    source_tier_label: str
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_label: str
    unverified: bool
    source_urls: list[str] = Field(default_factory=list)
    image_url: str | None = None
    claims: list[Claim] = Field(default_factory=list)
    affected_companies: list[str] = Field(default_factory=list)
    affected_tickers: list[str] = Field(default_factory=list)


class DailyDigest(BaseModel):
    digest_date: str
    generated_at: datetime
    model: str
    top_stories: list[DigestStory] = Field(default_factory=list)
    sections: dict[str, list[DigestStory]] = Field(default_factory=dict)
    unverified_watchlist: list[Claim] = Field(default_factory=list)
    feed_status: dict[str, str] = Field(default_factory=dict)
    usage: dict[str, int | float | str | bool] = Field(default_factory=dict)
