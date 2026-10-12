from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime

from news_digest.cli import format_demo_summary, run_once
from news_digest.config import Settings
from news_digest.ingest import IngestResult
from news_digest.schemas import Article, FeedConfig


def _make_articles(section_counts: dict[str, int]) -> list[Article]:
    articles = []
    index = 0
    for section, count in section_counts.items():
        for i in range(count):
            index += 1
            articles.append(
                Article(
                    id=f"a{index}",
                    title=f"{section.title()} story {i}",
                    url=f"https://example.com/{section}-{i}",
                    source_id="fixture",
                    source_name="Fixture Feed",
                    section=section,
                    published_at=datetime(2026, 10, 11, min(index, 23), 0, tzinfo=UTC),
                    summary_text=f"{section.title()} story {i} has enough detail for a deterministic summary.",
                )
            )
    return articles


async def _fake_fetcher(
    feeds: list[FeedConfig],
    timeout_seconds: float,
    max_articles_per_feed: int,
) -> IngestResult:
    articles = _make_articles({"tech": 6, "political": 2, "finance": 2})
    return IngestResult(articles=articles, feed_status={"fixture": "ok: 10 articles"})


async def _fake_fetcher_no_political(
    feeds: list[FeedConfig],
    timeout_seconds: float,
    max_articles_per_feed: int,
) -> IngestResult:
    articles = _make_articles({"tech": 3, "finance": 2})
    return IngestResult(articles=articles, feed_status={"fixture": "ok: 5 articles"})


def _settings(tmp_path) -> Settings:
    return Settings(
        gemini_api_key=None,
        output_dir=tmp_path,
        send_email=False,
        digest_s3_bucket="",
        rss_feeds_file=tmp_path / "unused.yaml",
    )


def test_cli_run_groups_articles_into_sections(tmp_path) -> None:
    settings = _settings(tmp_path)
    result = asyncio.run(
        run_once(
            settings,
            digest_date=date(2026, 10, 11),
            no_send=True,
            feed_configs=[],
            fetcher=_fake_fetcher,
        )
    )

    assert set(result.digest.sections) == {"tech", "political", "finance"}
    assert len(result.digest.sections["tech"]) <= 5


def test_format_demo_summary_lists_sentences_per_section(tmp_path) -> None:
    settings = _settings(tmp_path)
    result = asyncio.run(
        run_once(
            settings,
            digest_date=date(2026, 10, 11),
            no_send=True,
            feed_configs=[],
            fetcher=_fake_fetcher,
        )
    )

    summary = format_demo_summary(result)

    assert "Morning Brief demo for" in summary
    assert "Tech" in summary and "Political" in summary and "Finance" in summary


def test_cli_run_handles_a_section_with_no_articles(tmp_path) -> None:
    settings = _settings(tmp_path)
    result = asyncio.run(
        run_once(
            settings,
            digest_date=date(2026, 10, 11),
            no_send=True,
            feed_configs=[],
            fetcher=_fake_fetcher_no_political,
        )
    )

    assert result.digest.sections["political"] == []
