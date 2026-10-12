from __future__ import annotations

from news_digest.rss import deduplicate_articles
from news_digest.schemas import Article


def select_top_stories(articles: list[Article], limit: int) -> list[Article]:
    """
    Select top stories by deduplicating and sorting by recency.

    Args:
        articles: List of Article objects to process
        limit: Maximum number of articles to return

    Returns:
        List of the most recent articles (up to limit), with duplicates removed.
        Articles are sorted by published_at descending, with None values last.
    """
    # Deduplicate articles
    deduped = deduplicate_articles(articles)

    # Sort by published_at descending, with None values last
    sorted_articles = sorted(
        deduped,
        key=lambda a: (a.published_at is None, -a.published_at.timestamp() if a.published_at else 0),
    )

    # Return up to limit articles
    return sorted_articles[:limit]
