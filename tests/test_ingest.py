from __future__ import annotations

from pathlib import Path

from news_digest.rss import deduplicate_articles, parse_feed
from news_digest.schemas import Article, FeedConfig

FIXTURES = Path(__file__).parent / "fixtures"


def test_rss_item_normalization() -> None:
    feed = FeedConfig(
        id="primary",
        name="Primary",
        url="https://example.com/feed.xml",
        section="tech",
    )
    articles = parse_feed(feed, (FIXTURES / "feed_primary.xml").read_text(encoding="utf-8"))

    assert articles[0].title == "OpenAI releases a new agent safety report"
    assert articles[0].url == "https://example.com/openai-agent-safety-report"
    assert articles[0].section == "tech"
    assert articles[0].published_at is not None


def test_duplicate_article_detection() -> None:
    primary = FeedConfig(
        id="primary",
        name="Primary",
        url="https://example.com/feed.xml",
        section="tech",
    )
    secondary = FeedConfig(
        id="secondary",
        name="Secondary",
        url="https://example-news.com/feed.xml",
        section="tech",
    )
    articles = parse_feed(primary, (FIXTURES / "feed_primary.xml").read_text(encoding="utf-8"))
    articles += parse_feed(secondary, (FIXTURES / "feed_secondary.xml").read_text(encoding="utf-8"))

    deduped = deduplicate_articles(articles)

    assert len(articles) == 6
    assert len(deduped) == 5
    openai_article = next(article for article in deduped if "openai-agent-safety-report" in article.url)
    assert openai_article.source_id == "primary:primary"


def test_parse_feed_excludes_by_category_author_and_title_pattern() -> None:
    content = """<?xml version="1.0"?>
    <rss version="2.0"><channel>
      <item>
        <title>Kept hard news story</title>
        <link>https://example.com/kept</link>
        <description>A real news item.</description>
        <category>News</category>
      </item>
      <item>
        <title>Match result nobody asked for</title>
        <link>https://example.com/sports</link>
        <description>A sports recap.</description>
        <category>Sport</category>
      </item>
      <item>
        <title>An advice column</title>
        <link>https://example.com/advice</link>
        <description>Dear reader...</description>
        <author>Quentin Fottrell</author>
      </item>
      <item>
        <title>Trading Day: Fog of war</title>
        <link>https://example.com/trading-day</link>
        <description></description>
      </item>
    </channel></rss>
    """
    feed = FeedConfig(
        id="curated",
        name="Curated",
        url="https://example.com/feed.xml",
        section="finance",
        exclude_categories=["Sport"],
        exclude_authors=["Quentin Fottrell"],
        exclude_title_patterns=["^Trading Day:"],
    )
    articles = parse_feed(feed, content)
    assert [article.title for article in articles] == ["Kept hard news story"]


def test_parse_feed_excludes_question_titles_unconditionally() -> None:
    """Question-style headlines are explainer/opinion pieces, not a fact -- dropped for every feed."""
    content = """<?xml version="1.0"?>
    <rss version="2.0"><channel>
      <item>
        <title>Kept hard news story</title>
        <link>https://example.com/kept</link>
        <description>A real news item.</description>
      </item>
      <item>
        <title>Why is BYD stock sliding today?</title>
        <link>https://example.com/explainer</link>
        <description>An explainer piece.</description>
      </item>
    </channel></rss>
    """
    feed = FeedConfig(id="plain", name="Plain", url="https://example.com/feed.xml", section="finance")
    articles = parse_feed(feed, content)
    assert [article.title for article in articles] == ["Kept hard news story"]


def test_parse_feed_excludes_engadget_style_how_to_and_guide_content() -> None:
    """Engadget's firehose mixes real news with how-to/buying-guide pieces -- same pattern as Wired."""
    content = """<?xml version="1.0"?>
    <rss version="2.0"><channel>
      <item>
        <title>Norway fined a Microsoft subsidiary $9.6 million for misusing data</title>
        <link>https://example.com/news</link>
        <description>Real news.</description>
        <category>News</category>
      </item>
      <item>
        <title>How to turn your old hard drives into a RAID array</title>
        <link>https://example.com/howto</link>
        <description>A guide.</description>
        <category>Computing</category>
      </item>
      <item>
        <title>Don't buy a cheap Android phone without these features</title>
        <link>https://example.com/buying-guide</link>
        <description>A buying guide.</description>
        <category>Buying Guides</category>
      </item>
      <item>
        <title>Why are your iPhone photos so blurry (and how to improve it)</title>
        <link>https://example.com/explainer</link>
        <description>An explainer.</description>
        <category>Smartphones</category>
      </item>
      <item>
        <title>2027 Rivian R2 review: The Goldilocks electric SUV</title>
        <link>https://example.com/review</link>
        <description>A review.</description>
        <category>Reviews</category>
      </item>
    </channel></rss>
    """
    feed = FeedConfig(
        id="engadget",
        name="Engadget",
        url="https://example.com/feed.xml",
        section="tech",
        exclude_categories=["Reviews", "Buying Guides"],
        exclude_title_patterns=["^How to\\b", "^Don't\\b", "^Here's\\b", "^Why\\b"],
    )
    articles = parse_feed(feed, content)
    assert [article.title for article in articles] == [
        "Norway fined a Microsoft subsidiary $9.6 million for misusing data"
    ]


def test_duplicate_article_detection_by_title_across_different_urls() -> None:
    """Different sources with different URLs but the same headline should dedupe by title."""
    bbc = Article(
        id="bbc-1",
        title="Senate passes funding bill",
        url="https://bbc.com/senate-funding-bill",
        source_id="bbc:bbc",
        source_name="BBC",
        section="political",
    )
    npr = Article(
        id="npr-1",
        title="Senate passes funding bill",
        url="https://npr.org/senate-funding-bill",
        source_id="npr:npr",
        source_name="NPR",
        section="political",
    )
    the_hill = Article(
        id="hill-1",
        title="Senate passes funding bill",
        url="https://thehill.com/senate-funding-bill",
        source_id="hill:hill",
        source_name="The Hill",
        section="political",
    )

    deduped = deduplicate_articles([bbc, npr, the_hill])

    assert len(deduped) == 1
    assert deduped[0].source_id == "bbc:bbc"  # first-seen wins
