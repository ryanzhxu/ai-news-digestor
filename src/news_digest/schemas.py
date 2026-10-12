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
    section: str | None = None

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
    section: str | None = None
    published_at: datetime | None = None
    summary_text: str | None = None
    raw_excerpt: str | None = None


class DigestStory(BaseModel):
    section: str
    lead: str
    rest: str
    source_name: str
    source_url: str
    published_at: datetime | None = None


class DailyDigest(BaseModel):
    digest_date: str
    generated_at: datetime
    model: str
    sections: dict[str, list[DigestStory]] = Field(default_factory=dict)
    feed_status: dict[str, str] = Field(default_factory=dict)
    usage: dict = Field(default_factory=dict)
