from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from news_digest.schemas import Article
from news_digest.summarize import build_daily_digest


def _article(title: str, source_id: str) -> Article:
    return Article(
        id=f"{source_id}-{title.replace(' ', '-')}",
        title=title,
        url=f"https://example.com/{source_id}/{title.replace(' ', '-')}",
        source_id=source_id,
        source_name=source_id.title(),
        source_tier=2,
        published_at=datetime(2026, 5, 22, 12, tzinfo=UTC),
        summary_text=f"{title} was reported with enough detail for summary generation.",
    )


@pytest.mark.anyio
async def test_correlated_articles_render_as_one_story_with_multiple_sources() -> None:
    digest = await build_daily_digest(
        articles=[
            _article("Regulator publishes AI model disclosure guidance", "source_a"),
            _article("AI model disclosure guidance published by regulator", "source_b"),
        ],
        feed_status={"source_a": "ok: 1 articles", "source_b": "ok: 1 articles"},
        digest_date=date(2026, 5, 22),
        model="none",
        gemini_client=None,
    )

    assert len(digest.top_stories) == 1
    assert len(digest.top_stories[0].source_urls) == 2
    assert digest.top_stories[0].claims[0].sources_checked == 2
