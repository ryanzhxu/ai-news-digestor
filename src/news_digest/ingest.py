from __future__ import annotations

import asyncio
from collections.abc import Iterable
from dataclasses import dataclass

from news_digest.httpclient import build_async_client, fetch_text, probe_url
from news_digest.rss import deduplicate_articles, parse_feed
from news_digest.schemas import Article, FeedConfig


class FeedIngestError(RuntimeError):
    def __init__(self, message: str, feed_status: dict[str, str]) -> None:
        super().__init__(message)
        self.feed_status = feed_status


@dataclass(frozen=True)
class IngestResult:
    articles: list[Article]
    feed_status: dict[str, str]


async def fetch_articles(
    feeds: Iterable[FeedConfig],
    timeout_seconds: float,
    max_articles_per_feed: int,
) -> IngestResult:
    feed_list = list(feeds)
    async with build_async_client(timeout_seconds) as client:
        results = await asyncio.gather(
            *[
                _fetch_one_feed(feed, client, max_articles_per_feed)
                for feed in feed_list
            ],
            return_exceptions=True,
        )

    articles: list[Article] = []
    feed_status: dict[str, str] = {}
    for feed, result in zip(feed_list, results, strict=True):
        if isinstance(result, Exception):
            feed_status[feed.id] = f"failed: {result}"
            continue
        parsed_articles = result
        articles.extend(parsed_articles)
        feed_status[feed.id] = f"ok: {len(parsed_articles)} articles"

    if not articles:
        raise FeedIngestError("All feeds failed or returned no usable articles", feed_status)

    return IngestResult(articles=deduplicate_articles(articles), feed_status=feed_status)


async def _fetch_one_feed(feed: FeedConfig, client: object, max_articles: int) -> list[Article]:
    content = await fetch_text(client, feed.url_str)
    return parse_feed(feed, content, limit=max_articles)


async def validate_feeds(feeds: Iterable[FeedConfig], timeout_seconds: float) -> dict[str, str]:
    async with build_async_client(timeout_seconds) as client:
        results = await asyncio.gather(
            *[probe_url(client, feed.url_str) for feed in feeds],
            return_exceptions=True,
        )
    statuses: dict[str, str] = {}
    for feed, result in zip(feeds, results, strict=True):
        if isinstance(result, Exception):
            statuses[feed.id] = f"failed: {result}"
        else:
            status_code, content_type = result
            statuses[feed.id] = f"ok: HTTP {status_code}, {content_type or 'unknown type'}"
    return statuses
