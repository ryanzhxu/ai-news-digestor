from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime

from pydantic import BaseModel, Field

from news_digest.fact_check import build_claims, claim_for_article, confidence_label
from news_digest.feeds import source_tier_label
from news_digest.gemini_client import GeminiClient
from news_digest.schemas import Article, Claim, DailyDigest, DigestStory

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = """You are an AI news editor. You summarize only from the provided articles and source metadata.
Do not invent facts. Do not use outside knowledge unless explicitly provided.
When a claim is weak, single-source, rumored, leaked, or not confirmed by a primary source, mark it unverified.
Write concise, plain-English summaries for a busy technical reader.
Every story must cite source URLs from the input.
Return only valid JSON that matches the requested schema."""


class LLMStory(BaseModel):
    source_urls: list[str] = Field(default_factory=list)
    title: str
    why_it_matters: str
    bullets: list[str] = Field(default_factory=list)
    category: str
    affected_companies: list[str] = Field(default_factory=list)
    affected_tickers: list[str] = Field(default_factory=list)


class LLMOutput(BaseModel):
    stories: list[LLMStory] = Field(default_factory=list)


async def build_daily_digest(
    articles: list[Article],
    feed_status: dict[str, str],
    digest_date: date,
    model: str,
    gemini_client: GeminiClient | None = None,
) -> DailyDigest:
    generated_at = datetime.now(UTC)
    claims = build_claims(articles, generated_at)
    stories = deterministic_stories(articles, claims)
    usage: dict[str, int | float | str | bool] = {"model": model}

    if gemini_client is None:
        usage["model_skipped"] = True
    else:
        try:
            llm_result = await gemini_client.generate_structured(
                prompt=_build_llm_prompt(stories, articles),
                output_model=LLMOutput,
                system_instruction=SYSTEM_PROMPT,
            )
            stories = merge_llm_stories(stories, llm_result.data)
            usage.update(llm_result.usage)
            usage["model_failed"] = False
        except Exception as exc:  # noqa: BLE001 - fallback is an explicit product requirement
            logger.exception("Gemini summarization failed; using deterministic fallback")
            usage["model_failed"] = True
            usage["fallback_reason"] = str(exc)

    stories = sorted(
        stories,
        key=lambda story: (story.confidence, not story.unverified, len(story.source_urls)),
        reverse=True,
    )
    top_stories = stories[:5]
    sections = group_sections(stories)
    unverified_watchlist = [claim for claim in claims if claim.unverified]
    return DailyDigest(
        digest_date=digest_date.isoformat(),
        generated_at=generated_at,
        model=model,
        top_stories=top_stories,
        sections=sections,
        unverified_watchlist=unverified_watchlist,
        feed_status=feed_status,
        usage=usage,
    )


def deterministic_stories(articles: list[Article], claims: list[Claim]) -> list[DigestStory]:
    sorted_articles = sorted(
        articles,
        key=lambda article: (
            article.published_at or datetime.min.replace(tzinfo=UTC),
            -article.source_tier,
        ),
        reverse=True,
    )
    articles_by_id = {article.id: article for article in articles}
    seen_claim_keys: set[tuple[str, ...]] = set()
    stories: list[DigestStory] = []
    for article in sorted_articles:
        claim = claim_for_article(article, claims)
        claim_key = tuple(sorted(claim.article_ids)) if claim else (article.id,)
        if claim_key in seen_claim_keys:
            continue
        seen_claim_keys.add(claim_key)

        source_articles = [articles_by_id[article_id] for article_id in claim_key if article_id in articles_by_id]
        source_urls = [source_article.url for source_article in source_articles] or [article.url]
        best_tier = min((source_article.source_tier for source_article in source_articles), default=article.source_tier)
        image_url = next((source_article.image_url for source_article in source_articles if source_article.image_url), None)
        confidence = claim.confidence if claim else 0.5
        unverified = claim.unverified if claim else article.source_tier > 1
        category = classify_category(article)
        stories.append(
            DigestStory(
                title=article.title,
                why_it_matters=why_it_matters(category, article),
                bullets=story_bullets(article),
                category=category,
                source_tier_label=source_tier_label(best_tier),
                confidence=confidence,
                confidence_label=confidence_label(confidence),
                unverified=unverified,
                source_urls=source_urls,
                image_url=image_url,
                claims=[claim] if claim else [],
                affected_companies=affected_companies(article),
                affected_tickers=[],
            )
        )
    return stories


def merge_llm_stories(candidates: list[DigestStory], output: LLMOutput) -> list[DigestStory]:
    by_url = {url: story for story in candidates for url in story.source_urls}
    merged: list[DigestStory] = []
    used_candidate_ids: set[int] = set()

    for llm_story in output.stories:
        candidate = next((by_url.get(url) for url in llm_story.source_urls if url in by_url), None)
        if candidate is None:
            continue
        used_candidate_ids.add(id(candidate))
        merged.append(
            candidate.model_copy(
                update={
                    "title": llm_story.title or candidate.title,
                    "why_it_matters": llm_story.why_it_matters or candidate.why_it_matters,
                    "bullets": llm_story.bullets[:3] or candidate.bullets,
                    "category": normalize_category(llm_story.category),
                    "affected_companies": llm_story.affected_companies,
                    "affected_tickers": llm_story.affected_tickers,
                    "image_url": candidate.image_url,
                }
            )
        )

    merged.extend(story for story in candidates if id(story) not in used_candidate_ids)
    return merged


def group_sections(stories: list[DigestStory]) -> dict[str, list[DigestStory]]:
    sections = {"Market": [], "Product": [], "Research": [], "Regulation": [], "Other": []}
    for story in stories:
        category = normalize_category(story.category)
        sections.setdefault(category, []).append(story)
    return {name: section[:6] for name, section in sections.items() if section}


def classify_category(article: Article) -> str:
    text = f"{article.title} {article.summary_text or ''} {' '.join(article.tags)}".lower()
    if any(term in text for term in ("regulation", "regulator", "policy", "law", "safety")):
        return "Regulation"
    if any(term in text for term in ("funding", "revenue", "valuation", "market", "stock")):
        return "Market"
    if any(term in text for term in ("paper", "research", "benchmark", "dataset", "training")):
        return "Research"
    if any(term in text for term in ("launch", "release", "api", "product", "feature", "app")):
        return "Product"
    return "Other"


def normalize_category(category: str) -> str:
    normalized = category.strip().title()
    if normalized in {"Market", "Product", "Research", "Regulation"}:
        return normalized
    return "Other"


def why_it_matters(category: str, article: Article) -> str:
    source = article.source_name
    if category == "Market":
        return f"It may affect AI company strategy, financing, or competitive positioning reported by {source}."
    if category == "Product":
        return "It signals a product or platform shift that technical teams may need to track."
    if category == "Research":
        return "It points to research progress or evaluation claims worth comparing against primary sources."
    if category == "Regulation":
        return "It could change compliance, safety, or deployment expectations for AI systems."
    return f"It is a notable AI update from {source} that may matter for the broader ecosystem."


def story_bullets(article: Article) -> list[str]:
    excerpt = article.summary_text or article.raw_excerpt or ""
    if not excerpt:
        return [f"Source headline from {article.source_name}.", "Read the linked source for details."]
    sentences = [part.strip() for part in excerpt.replace("\n", " ").split(". ") if part.strip()]
    bullets = [sentence.rstrip(".") + "." for sentence in sentences[:2]]
    if len(bullets) == 1:
        bullets.append(f"Reported by {article.source_name}.")
    return bullets[:3]


def affected_companies(article: Article) -> list[str]:
    companies = {
        "Anthropic": ("anthropic", "claude"),
        "Google": ("google", "gemini", "deepmind"),
        "Hugging Face": ("hugging face", "transformers"),
        "Meta": ("meta", "llama"),
        "Microsoft": ("microsoft", "copilot"),
        "NVIDIA": ("nvidia", "gpu"),
        "OpenAI": ("openai", "chatgpt", "gpt"),
    }
    text = f"{article.title} {article.summary_text or ''}".lower()
    return [name for name, markers in companies.items() if any(marker in text for marker in markers)]


def _build_llm_prompt(stories: list[DigestStory], articles: list[Article]) -> str:
    source_payload = [
        {
            "title": article.title,
            "source_name": article.source_name,
            "source_tier": article.source_tier,
            "url": article.url,
            "published_at": article.published_at.isoformat() if article.published_at else None,
            "excerpt": article.summary_text or article.raw_excerpt,
        }
        for article in articles[:25]
    ]
    deterministic_hints = [
        {
            "title": story.title,
            "source_urls": story.source_urls,
            "category": story.category,
            "confidence": story.confidence,
            "confidence_label": story.confidence_label,
            "unverified": story.unverified,
            "claims": [claim.model_dump(mode="json") for claim in story.claims],
        }
        for story in stories[:25]
    ]
    return json.dumps(
        {
            "instructions": (
                "Create concise story summaries. Keep source URLs from the input. "
                "Do not raise confidence or remove unverified flags; the application enforces those."
            ),
            "articles": source_payload,
            "deterministic_confidence_hints": deterministic_hints,
            "response_schema": LLMOutput.model_json_schema(),
        },
        ensure_ascii=True,
    )
