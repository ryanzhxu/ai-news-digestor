from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from news_digest.feeds import load_feed_configs
from news_digest.gemini_client import GeminiClient
from news_digest.ingest import FeedIngestError, fetch_articles
from news_digest.schemas import Article

_CITY_KEYWORD_RE = re.compile(r"(四会|肇庆|zhaoqing|sihui|guangdong|广东)", re.IGNORECASE)


@dataclass(frozen=True)
class CitySection:
    city_name_cn: str
    generated_at: datetime
    summaries_cn: list[str]
    source_urls: list[str]
    feed_status: dict[str, str]
    model_used: str
    model_failed: bool


class CitySummaryOutput(BaseModel):
    summaries_cn: list[str] = Field(default_factory=list)


async def build_city_section(
    *,
    city_name_cn: str,
    city_feeds_file: Path,
    timeout_seconds: float,
    max_articles_per_feed: int,
    max_stories: int,
    model: str,
    gemini_client: GeminiClient | None,
    keyword_pattern: str | None = None,
    prompt_focus: str | None = None,
) -> CitySection | None:
    feeds = load_feed_configs(city_feeds_file)
    try:
        ingest_result = await fetch_articles(
            feeds=feeds,
            timeout_seconds=timeout_seconds,
            max_articles_per_feed=max_articles_per_feed,
        )
    except FeedIngestError:
        return CitySection(
            city_name_cn=city_name_cn,
            generated_at=datetime.now(UTC),
            summaries_cn=[f"今日未检索到可用的{city_name_cn}本地新闻源，请稍后重试。"],
            source_urls=[],
            feed_status={},
            model_used=model,
            model_failed=False,
        )
    city_articles = filter_city_articles(ingest_result.articles, keyword_pattern=keyword_pattern)
    if not city_articles:
        return CitySection(
            city_name_cn=city_name_cn,
            generated_at=datetime.now(UTC),
            summaries_cn=[f"今日未检索到与{city_name_cn}相关的新闻条目。"],
            source_urls=[],
            feed_status=ingest_result.feed_status,
            model_used=model,
            model_failed=False,
        )

    city_articles = city_articles[:max_stories]
    summaries_cn = deterministic_city_summaries(city_articles)
    model_failed = False
    if gemini_client is not None:
        try:
            llm_result = await gemini_client.generate_structured(
                prompt=_build_city_prompt(
                    city_name_cn,
                    city_articles,
                    max_stories,
                    prompt_focus=prompt_focus,
                ),
                output_model=CitySummaryOutput,
                system_instruction=(
                    "你是中文新闻编辑。只根据输入信息总结，不要编造事实。"
                    "输出简洁、明确、可直接阅读。返回 JSON。"
                ),
            )
            if llm_result.data.summaries_cn:
                summaries_cn = llm_result.data.summaries_cn[:max_stories]
        except Exception:
            model_failed = True

    return CitySection(
        city_name_cn=city_name_cn,
        generated_at=datetime.now(UTC),
        summaries_cn=summaries_cn[:max_stories],
        source_urls=_diverse_source_urls(city_articles),
        feed_status=ingest_result.feed_status,
        model_used=model,
        model_failed=model_failed,
    )


def filter_city_articles(articles: list[Article], keyword_pattern: str | None = None) -> list[Article]:
    keyword_re = re.compile(keyword_pattern, re.IGNORECASE) if keyword_pattern else _CITY_KEYWORD_RE
    filtered: list[Article] = []
    for article in articles:
        text = f"{article.title} {article.summary_text or ''} {article.raw_excerpt or ''}"
        if keyword_re.search(text):
            filtered.append(article)
    return sorted(
        filtered,
        key=lambda article: article.published_at or datetime.min.replace(tzinfo=UTC),
        reverse=True,
    )


def deterministic_city_summaries(articles: list[Article]) -> list[str]:
    summaries: list[str] = []
    for article in articles:
        headline = article.title.strip()
        excerpt = (article.summary_text or article.raw_excerpt or "").strip()
        if excerpt:
            snippet = excerpt.replace("\n", " ")[:90]
            summaries.append(f"{headline}：{snippet}")
        else:
            summaries.append(f"{headline}：请查看原文获取详细信息。")
    return summaries


def _build_city_prompt(
    city_name_cn: str,
    articles: list[Article],
    max_stories: int,
    prompt_focus: str | None,
) -> str:
    payload = [
        {
            "title": article.title,
            "summary": article.summary_text or article.raw_excerpt,
            "url": article.url,
            "published_at": article.published_at.isoformat() if article.published_at else None,
            "source_name": article.source_name,
        }
        for article in articles[:max_stories]
    ]
    return json.dumps(
        {
            "city": city_name_cn,
            "instructions": (
                "请用中文输出要点，每条不超过两句话。"
                "保持客观，不要添加输入外信息。"
            ),
            "focus": prompt_focus or "",
            "articles": payload,
            "response_schema": CitySummaryOutput.model_json_schema(),
        },
        ensure_ascii=False,
    )


def _diverse_source_urls(articles: list[Article], limit: int = 8) -> list[str]:
    selected: list[str] = []
    seen_domains: set[str] = set()
    for article in articles:
        domain = urlparse(article.url).netloc.lower()
        if not domain or domain in seen_domains:
            continue
        seen_domains.add(domain)
        selected.append(article.url)
        if len(selected) >= limit:
            break
    if selected:
        return selected
    return [article.url for article in articles[:limit]]
