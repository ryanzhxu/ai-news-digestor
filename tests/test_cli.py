from __future__ import annotations

import asyncio
import json
from datetime import UTC, date, datetime

from news_digest.cli import format_demo_summary, run_once
from news_digest.config import Settings
from news_digest.ingest import IngestResult
from news_digest.schemas import Article, FeedConfig


async def _fake_fetcher(
    feeds: list[FeedConfig],
    timeout_seconds: float,
    max_articles_per_feed: int,
) -> IngestResult:
    titles = [
        "OpenAI publishes agent safety report",
        "Google launches AI coding tool",
        "DeepMind releases research dataset",
        "Hugging Face adds model hosting feature",
        "TechCrunch reports AI startup funding",
        "Regulator updates AI disclosure guidance",
    ]
    articles = [
        Article(
            id=f"a{index}",
            title=title,
            url=f"https://example.com/story-{index}",
            source_id="fixture",
            source_name="Fixture Feed",
            source_tier=1 if index < 4 else 2,
            published_at=datetime(2026, 5, 22, 12 - index, tzinfo=UTC),
            summary_text=f"{title} has enough detail for a deterministic summary.",
        )
        for index, title in enumerate(titles)
    ]
    return IngestResult(articles=articles, feed_status={"fixture": "ok: 6 articles"})


def test_cli_run_with_mocked_feeds_and_no_gemini(tmp_path) -> None:
    settings = Settings(
        gemini_api_key=None,
        output_dir=tmp_path,
        send_email=False,
        digest_s3_bucket="",
        rss_feeds_file=tmp_path / "unused.yaml",
    )
    result = asyncio.run(
        run_once(
            settings,
            digest_date=date(2026, 5, 22),
            no_send=True,
            feed_configs=[],
            fetcher=_fake_fetcher,
        )
    )

    assert result.email_sent is False
    assert len(result.digest.top_stories) == 5
    assert (tmp_path / "latest.json").exists()
    assert (tmp_path / "latest.html").exists()
    assert (tmp_path / "latest.txt").exists()
    payload = json.loads((tmp_path / "latest.json").read_text(encoding="utf-8"))
    assert payload["usage"]["model_skipped"] is True
    assert all(story["source_urls"] for story in payload["top_stories"])
    assert all("risk_score" in story["claims"][0] for story in payload["top_stories"])


def test_format_demo_summary_includes_fact_check_details(tmp_path) -> None:
    settings = Settings(
        gemini_api_key=None,
        output_dir=tmp_path,
        send_email=False,
        digest_s3_bucket="",
        rss_feeds_file=tmp_path / "unused.yaml",
    )
    result = asyncio.run(
        run_once(
            settings,
            digest_date=date(2026, 5, 22),
            no_send=True,
            feed_configs=[],
            fetcher=_fake_fetcher,
        )
    )

    summary = format_demo_summary(result)

    assert "AI News Digest demo for 2026-05-22" in summary
    assert "Feed status:" in summary
    assert "risk" in summary
    assert "source(s) checked" in summary
