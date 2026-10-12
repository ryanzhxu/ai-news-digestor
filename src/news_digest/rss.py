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
_IMG_RE = re.compile(r"""<img[^>]+src=["']([^"']+)["']""", re.IGNORECASE)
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

    articles: list[Article] = []
    for entry in parsed.entries[:limit]:
        title = strip_html(entry.get("title"))
        raw_summary_html = entry.get("summary") or entry.get("description") or ""
        url = _extract_primary_article_url(entry, raw_summary_html) or entry.get("link") or entry.get("id") or ""
        if not title or not url:
            continue
        raw_excerpt = strip_html(raw_summary_html or entry.get("subtitle"))
        image_url = _extract_image_url(entry)
        source_name = _extract_source_name(entry) or feed.name
        source_id = _source_id(feed.id, source_name)
        tags = [
            strip_html(tag.get("term"))
            for tag in entry.get("tags", [])
            if isinstance(tag, dict) and tag.get("term")
        ]
        articles.append(
            Article(
                id=article_id(url, title),
                title=title,
                url=canonicalize_url(url),
                source_id=source_id,
                source_name=source_name,
                source_tier=feed.source_tier,
                published_at=parse_entry_datetime(entry),
                summary_text=raw_excerpt[:700] if raw_excerpt else None,
                raw_excerpt=raw_excerpt or None,
                image_url=image_url,
                tags=tags,
            )
        )
    return articles


def _extract_image_url(entry: dict) -> str | None:
    media_thumbnail = entry.get("media_thumbnail")
    if isinstance(media_thumbnail, list):
        for item in media_thumbnail:
            if isinstance(item, dict) and item.get("url"):
                return canonicalize_url(str(item["url"]))
    media_content = entry.get("media_content")
    if isinstance(media_content, list):
        for item in media_content:
            if isinstance(item, dict) and item.get("url"):
                return canonicalize_url(str(item["url"]))
    for key in ("summary", "description", "content"):
        value = entry.get(key)
        if isinstance(value, str):
            match = _IMG_RE.search(value)
            if match:
                return canonicalize_url(match.group(1))
        if isinstance(value, list):
            for chunk in value:
                if isinstance(chunk, dict):
                    html_value = chunk.get("value")
                    if isinstance(html_value, str):
                        match = _IMG_RE.search(html_value)
                        if match:
                            return canonicalize_url(match.group(1))
    return None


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
    seen: dict[str, Article] = {}
    for article in articles:
        key = canonicalize_url(article.url) or normalize_title(article.title)
        existing = seen.get(key)
        if existing is None:
            seen[key] = article
            continue
        if article.source_tier < existing.source_tier:
            seen[key] = article
    return list(seen.values())
