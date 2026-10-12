from datetime import UTC, datetime

from news_digest.schemas import Article
from news_digest.select import select_top_stories


def _article(
    title: str,
    published_at: datetime | None = None,
    id: str | None = None,
    url: str | None = None,
    source_id: str = "test:test",
    source_name: str = "Test Source",
) -> Article:
    """Helper to create minimal valid Article for testing."""
    # Use title-based id/url if not provided to avoid collisions
    unique_id = id if id is not None else f"id-{hash(title) & 0xffff:04x}"
    unique_url = url if url is not None else f"https://example.com/{unique_id}"
    return Article(
        id=unique_id,
        title=title,
        url=unique_url,
        source_id=source_id,
        source_name=source_name,
        published_at=published_at,
    )


def test_select_top_stories_dedupes_and_sorts_by_recency():
    old = _article("Old story", published_at=datetime(2026, 10, 9, tzinfo=UTC))
    new = _article("New story", published_at=datetime(2026, 10, 11, tzinfo=UTC))
    # Different URL from `new`, so this only collides on title, not URL.
    dup = _article(
        "New story",
        published_at=datetime(2026, 10, 11, tzinfo=UTC),
        url="https://example.com/new-story-duplicate",
    )
    result = select_top_stories([old, new, dup], limit=1)
    assert [a.title for a in result] == ["New story"]


def test_select_top_stories_dedupes_same_title_across_different_urls():
    bbc = _article(
        "Senate passes funding bill",
        published_at=datetime(2026, 10, 11, tzinfo=UTC),
        url="https://bbc.com/senate-funding-bill",
        source_name="BBC",
    )
    npr = _article(
        "Senate passes funding bill",
        published_at=datetime(2026, 10, 11, tzinfo=UTC),
        url="https://npr.org/senate-funding-bill",
        source_name="NPR",
    )
    result = select_top_stories([bbc, npr], limit=5)
    assert len(result) == 1


def test_select_top_stories_returns_fewer_than_limit_when_thin():
    result = select_top_stories([_article("Only story")], limit=5)
    assert len(result) == 1
