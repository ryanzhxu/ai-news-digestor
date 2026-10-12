from __future__ import annotations

import math
import re
from datetime import UTC, datetime, timedelta

from news_digest.rss import normalize_title
from news_digest.schemas import Article, Claim

_STOPWORDS = {
    "about",
    "after",
    "from",
    "into",
    "more",
    "news",
    "that",
    "their",
    "this",
    "with",
    "your",
}
_UNCERTAIN_RE = re.compile(
    r"\b(alleged|anonymous|benchmark|expected|future|leak|leaked|may|might|"
    r"planned|plans|reportedly|rumor|rumour|sources say|unnamed)\b",
    re.IGNORECASE,
)
_CONFLICT_RE = re.compile(r"\b(conflict|contradict|deny|denies|dispute|refute|reject)\b", re.I)


def confidence_label(score: float) -> str:
    if score >= 0.80:
        return "High"
    if score >= 0.55:
        return "Medium"
    return "Low"


def risk_label(score: float) -> str:
    if score >= 0.70:
        return "High"
    if score >= 0.40:
        return "Medium"
    return "Low"


def build_claims(articles: list[Article], generated_at: datetime | None = None) -> list[Claim]:
    generated_at = generated_at or datetime.now(UTC)
    clusters = cluster_articles(articles)
    return [_claim_for_cluster(cluster, generated_at) for cluster in clusters]


def cluster_articles(articles: list[Article]) -> list[list[Article]]:
    clusters: list[list[Article]] = []
    for article in articles:
        for cluster in clusters:
            if _articles_match(article, cluster[0]):
                cluster.append(article)
                break
        else:
            clusters.append([article])
    return clusters


def _articles_match(left: Article, right: Article) -> bool:
    title_similarity = _title_similarity(left.title, right.title)
    if title_similarity >= 0.52:
        return True
    if title_similarity < 0.38:
        return False
    if left.published_at and right.published_at:
        delta = abs((left.published_at - right.published_at).total_seconds())
        if delta > 72 * 3600:
            return False
    left_excerpt = (left.summary_text or left.raw_excerpt or "")[:220]
    right_excerpt = (right.summary_text or right.raw_excerpt or "")[:220]
    excerpt_similarity = _title_similarity(left_excerpt, right_excerpt)
    return excerpt_similarity >= 0.30


def claim_for_article(article: Article, claims: list[Claim]) -> Claim | None:
    for claim in claims:
        if article.id in claim.article_ids:
            return claim
    return None


def _claim_for_cluster(cluster: list[Article], generated_at: datetime) -> Claim:
    best_tier = min(article.source_tier for article in cluster)
    unique_sources = {article.source_id for article in cluster}
    unique_source_count = len(unique_sources)
    single_source = len(unique_sources) == 1
    corroborated = len(unique_sources) > 1
    text = _candidate_claim_text(cluster[0])
    joined_text = " ".join(_candidate_claim_text(article) for article in cluster)
    weak_claim = bool(_UNCERTAIN_RE.search(joined_text))
    conflicting = bool(_CONFLICT_RE.search(joined_text)) and corroborated
    older_than_48h = _is_older_than_48h(cluster, generated_at)

    score = {1: 0.75, 2: 0.55, 3: 0.35}[best_tier]
    score += _source_count_bonus(unique_source_count)
    if _has_primary_document(cluster):
        score += 0.05
    if weak_claim and best_tier != 1:
        score -= 0.15
    if single_source:
        score -= 0.10
    if older_than_48h:
        score -= 0.10
    if conflicting:
        score -= 0.20
    score = _clamp(score)
    risk = _clamp(1.0 - score)

    if conflicting:
        support_level = "conflicting_reports"
    elif best_tier == 1 and not conflicting:
        support_level = "verified_by_primary_source"
    elif corroborated:
        support_level = "cross_source_supported"
    else:
        support_level = "unverified"

    unverified = conflicting or (single_source and best_tier > 1) or (weak_claim and best_tier != 1)
    notes = _claim_notes(best_tier, corroborated, single_source, weak_claim, conflicting)
    return Claim(
        text=text,
        article_ids=[article.id for article in cluster],
        support_level=support_level,
        confidence=score,
        risk_score=risk,
        risk_label=risk_label(risk),
        sources_checked=unique_source_count,
        corroborating_sources=max(0, unique_source_count - 1),
        unverified=unverified,
        notes=f"{notes}; checked against {unique_source_count} unique source(s)",
    )


def _candidate_claim_text(article: Article) -> str:
    excerpt = article.summary_text or article.raw_excerpt or ""
    first_sentence = re.split(r"(?<=[.!?])\s+", excerpt, maxsplit=1)[0].strip()
    if first_sentence and len(first_sentence) >= 40:
        return first_sentence[:280]
    return article.title


def _title_similarity(left: str, right: str) -> float:
    left_terms = _significant_terms(left)
    right_terms = _significant_terms(right)
    if not left_terms or not right_terms:
        return 0.0
    return len(left_terms & right_terms) / len(left_terms | right_terms)


def _significant_terms(title: str) -> set[str]:
    normalized = normalize_title(title)
    return {term for term in normalized.split() if len(term) > 3 and term not in _STOPWORDS}


def _has_primary_document(cluster: list[Article]) -> bool:
    for article in cluster:
        url = article.url.lower()
        if article.source_tier == 1:
            return True
        if any(marker in url for marker in ("arxiv.org", "doi.org", "paper", "research")):
            return True
    return False


def _is_older_than_48h(cluster: list[Article], generated_at: datetime) -> bool:
    published = [article.published_at for article in cluster if article.published_at]
    if not published:
        return False
    newest = max(date.astimezone(UTC) for date in published)
    return newest < generated_at - timedelta(hours=48)


def _claim_notes(
    best_tier: int,
    corroborated: bool,
    single_source: bool,
    weak_claim: bool,
    conflicting: bool,
) -> str:
    notes: list[str] = []
    if best_tier == 1:
        notes.append("primary-source coverage present")
    if corroborated:
        notes.append("independent corroboration found")
    if single_source:
        notes.append("single-source coverage")
    if weak_claim:
        notes.append("future, benchmark, rumor, or unnamed-source language detected")
    if conflicting:
        notes.append("sources appear to conflict")
    return "; ".join(notes) or "deterministic source-quality score"


def _source_count_bonus(source_count: int) -> float:
    # Graduated corroboration bonus: confidence rises with additional independent sources.
    if source_count <= 1:
        return -0.10
    if source_count == 2:
        return 0.15
    if source_count == 3:
        return 0.20
    if source_count == 4:
        return 0.24
    return 0.25


def _clamp(score: float) -> float:
    return min(1.0, max(0.0, math.floor(score * 100 + 0.5) / 100))
