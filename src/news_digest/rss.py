from __future__ import annotations

import hashlib
import html
import re
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from time import struct_time
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import feedparser

from news_digest.schemas import Article, FeedConfig

_HTML_RE = re.compile(r"<[^>]+>")
_HREF_RE = re.compile(r"""<a[^>]+href=["']([^"']+)["']""", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")
_TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid"}


def strip_html(value: str | None) -> str:
    if not value:
        return ""
    text = _HTML_RE.sub(" ", value)
    return _WHITESPACE_RE.sub(" ", html.unescape(text)).strip()


def canonicalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    query = [
        (key, value)
        for key, value in parse_qsl(parsed.query, keep_blank_values=True)
        if not key.lower().startswith("utm_") and key.lower() not in _TRACKING_PARAMS
    ]
    normalized = parsed._replace(
        scheme=parsed.scheme.lower() or "https",
        netloc=parsed.netloc.lower(),
        path=parsed.path.rstrip("/") or parsed.path,
        query=urlencode(query),
        fragment="",
    )
    return urlunparse(normalized)


def article_id(url: str, title: str) -> str:
    key = canonicalize_url(url) or normalize_title(title)
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def normalize_title(title: str) -> str:
    text = re.sub(r"[^a-z0-9]+", " ", title.lower())
    return _WHITESPACE_RE.sub(" ", text).strip()


def parse_feed(feed: FeedConfig, content: str, limit: int | None = None) -> list[Article]:
    parsed = feedparser.parse(content)
    if parsed.bozo and not parsed.entries:
        raise ValueError(f"Could not parse feed {feed.id}: {parsed.bozo_exception}")

    exclude_categories = {term.lower() for term in feed.exclude_categories}
    exclude_authors = {author.lower() for author in feed.exclude_authors}
    exclude_title_patterns = [re.compile(pattern, re.IGNORECASE) for pattern in feed.exclude_title_patterns]

    articles: list[Article] = []
    for entry in parsed.entries[:limit]:
        title = strip_html(entry.get("title"))
        raw_summary_html = entry.get("summary") or entry.get("description") or ""
        url = _extract_primary_article_url(entry, raw_summary_html) or entry.get("link") or entry.get("id") or ""
        if not title or not url:
            continue
        if exclude_categories and _entry_categories(entry) & exclude_categories:
            continue
        if exclude_authors and _entry_author(entry).lower() in exclude_authors:
            continue
        if any(pattern.search(title) for pattern in exclude_title_patterns):
            continue
        if title.rstrip().endswith("?"):
            # Question-style headlines ("Why is X stock sliding today?") are explainer/opinion
            # pieces, not a statement of fact -- never a usable source for a one-fact-sentence digest.
            continue
        raw_excerpt = strip_html(raw_summary_html or entry.get("subtitle"))
        source_name = _extract_source_name(entry) or feed.name
        source_id = _source_id(feed.id, source_name)
        articles.append(
            Article(
                id=article_id(url, title),
                title=title,
                url=canonicalize_url(url),
                source_id=source_id,
                source_name=source_name,
                section=feed.section,
                published_at=parse_entry_datetime(entry),
                summary_text=raw_excerpt[:700] if raw_excerpt else None,
                raw_excerpt=raw_excerpt or None,
            )
        )
    return articles


def _entry_categories(entry: dict) -> set[str]:
    tags = entry.get("tags") or []
    return {strip_html(tag.get("term")).lower() for tag in tags if isinstance(tag, dict) and tag.get("term")}


def _entry_author(entry: dict) -> str:
    return strip_html(entry.get("author") or "")


def _extract_source_name(entry: dict) -> str | None:
    source = entry.get("source")
    if isinstance(source, dict):
        title = strip_html(source.get("title"))
        if title:
            return title
    return None


def _extract_primary_article_url(entry: dict, raw_summary_html: str | None) -> str | None:
    candidates: list[str] = []
    if isinstance(raw_summary_html, str) and raw_summary_html:
        candidates.extend(match.group(1) for match in _HREF_RE.finditer(raw_summary_html))
    links = entry.get("links")
    if isinstance(links, list):
        for link in links:
            if isinstance(link, dict) and link.get("href"):
                candidates.append(str(link["href"]))
    for candidate in candidates:
        parsed = urlparse(candidate)
        if parsed.netloc and "news.google.com" not in parsed.netloc.lower():
            return canonicalize_url(candidate)
    return None


def _source_id(feed_id: str, source_name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", source_name.lower()).strip("-")
    return f"{feed_id}:{slug}" if slug else feed_id


def parse_entry_datetime(entry: dict) -> datetime | None:
    parsed_time = (
        entry.get("published_parsed")
        or entry.get("updated_parsed")
        or entry.get("created_parsed")
    )
    if isinstance(parsed_time, struct_time):
        return datetime(*parsed_time[:6], tzinfo=UTC)

    for key in ("published", "updated", "created"):
        value = entry.get(key)
        if not value:
            continue
        try:
            parsed = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            continue
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    return None


def deduplicate_articles(articles: list[Article]) -> list[Article]:
    seen_urls: dict[str, Article] = {}
    for article in articles:
        key = canonicalize_url(article.url) or normalize_title(article.title)
        if key not in seen_urls:
            seen_urls[key] = article

    seen_titles: dict[str, Article] = {}
    for article in seen_urls.values():
        title_key = normalize_title(article.title)
        if title_key not in seen_titles:
            seen_titles[title_key] = article
    return list(seen_titles.values())
