from __future__ import annotations

from pathlib import Path

from news_digest.feeds import source_tier_label
from news_digest.rss import deduplicate_articles, parse_feed
from news_digest.schemas import FeedConfig

FIXTURES = Path(__file__).parent / "fixtures"


def test_rss_item_normalization() -> None:
    feed = FeedConfig(
        id="primary",
        name="Primary",
        url="https://example.com/feed.xml",
        source_tier=1,
        category="primary",
    )
    articles = parse_feed(feed, (FIXTURES / "feed_primary.xml").read_text(encoding="utf-8"))

    assert articles[0].title == "OpenAI releases a new agent safety report"
    assert articles[0].url == "https://example.com/openai-agent-safety-report"
    assert articles[0].source_tier == 1
    assert articles[0].published_at is not None


def test_duplicate_article_detection() -> None:
    primary = FeedConfig(
        id="primary",
        name="Primary",
        url="https://example.com/feed.xml",
        source_tier=1,
    )
    secondary = FeedConfig(
        id="secondary",
        name="Secondary",
        url="https://example-news.com/feed.xml",
        source_tier=2,
    )
    articles = parse_feed(primary, (FIXTURES / "feed_primary.xml").read_text(encoding="utf-8"))
    articles += parse_feed(secondary, (FIXTURES / "feed_secondary.xml").read_text(encoding="utf-8"))

    deduped = deduplicate_articles(articles)

    assert len(articles) == 6
    assert len(deduped) == 5
    assert any(article.source_tier == 1 for article in deduped)


def test_source_tier_labeling() -> None:
    assert source_tier_label(1) == "Tier 1 / Primary source"
    assert source_tier_label(2) == "Tier 2 / Reputable secondary source"
    assert source_tier_label(3) == "Tier 3 / Aggregator or weak source"
