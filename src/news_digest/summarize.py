from __future__ import annotations

import json
import logging
import re
from datetime import UTC, date, datetime

from pydantic import BaseModel, Field

from news_digest.gemini_client import GeminiClient
from news_digest.schemas import Article, DailyDigest, DigestStory
from news_digest.select import select_top_stories

logger = logging.getLogger(__name__)

SECTIONS = ("tech", "political", "finance")
STORIES_PER_SECTION = 5

SYSTEM_PROMPT = """You are a factual news editor. For each article you are given, write exactly \
one sentence that states only what happened, using only facts present in the supplied title and \
excerpt. Do not add opinion, speculation, analysis, predictions, or language about risk, danger, \
confidence, or likelihood. Do not invent facts or use outside knowledge. Do not editorialize.

Split your one sentence into two fields:
- "lead": the first six words of the sentence, verbatim.
- "rest": the remainder of the sentence, verbatim (including the final period).

Concatenating "lead" and "rest" with a single space must reproduce the exact sentence. Return one \
entry per article, matched to that article's source_url. Return only valid JSON matching the \
requested schema."""


class LLMStory(BaseModel):
    source_url: str
    lead: str
    rest: str


class LLMOutput(BaseModel):
    stories: list[LLMStory] = Field(default_factory=list)


_MIN_SENTENCE_LENGTH = 40
_MAX_FALLBACK_LENGTH = 280


def deterministic_lead_rest(article: Article) -> tuple[str, str]:
    """Split the first sentence of the article's text into a lead (~6 words) and the rest."""
    text = (article.summary_text or article.raw_excerpt or article.title or "").strip()
    if not text:
        return "", ""

    first_sentence = None
    search_start = 0
    while True:
        match = re.search(r"[.!?](?=\s|$)", text[search_start:])
        if match is None:
            first_sentence = None
            break
        end = search_start + match.end()
        candidate = text[:end].strip()
        if len(candidate) >= _MIN_SENTENCE_LENGTH:
            first_sentence = candidate
            break
        search_start = end

    if first_sentence is None:
        first_sentence = text[:_MAX_FALLBACK_LENGTH].strip()

    words = first_sentence.split(" ")
    lead = " ".join(words[:6]).strip()
    rest = " ".join(words[6:]).strip()
    return lead, rest


def _deterministic_story(article: Article, section: str) -> DigestStory:
    lead, rest = deterministic_lead_rest(article)
    return DigestStory(
        section=section,
        lead=lead,
        rest=rest,
        source_name=article.source_name,
        source_url=article.url,
        published_at=article.published_at,
    )


async def build_daily_digest(
    articles_by_section: dict[str, list[Article]],
    feed_status: dict[str, str],
    digest_date: date,
    model: str,
    gemini_client: GeminiClient | None = None,
) -> DailyDigest:
    generated_at = datetime.now(UTC)
    usage: dict[str, int | float | str | bool] = {"model": model}

    selected_by_section: dict[str, list[Article]] = {}
    stories_by_section: dict[str, list[DigestStory]] = {}
    for section in SECTIONS:
        selected = select_top_stories(articles_by_section.get(section, []), limit=STORIES_PER_SECTION)
        selected_by_section[section] = selected
        stories_by_section[section] = [_deterministic_story(article, section) for article in selected]

    all_selected_articles = [article for section in SECTIONS for article in selected_by_section[section]]

    if gemini_client is None or not all_selected_articles:
        usage["model_skipped"] = True
    else:
        try:
            llm_result = await gemini_client.generate_structured(
                prompt=_build_llm_prompt(all_selected_articles),
                output_model=LLMOutput,
                system_instruction=SYSTEM_PROMPT,
            )
            stories_by_section = _merge_llm_stories(stories_by_section, llm_result.data)
            usage.update(llm_result.usage)
            usage["model_failed"] = False
        except Exception as exc:  # noqa: BLE001 - fallback is an explicit product requirement
            logger.exception("Gemini summarization failed; using deterministic fallback")
            usage["model_failed"] = True
            usage["fallback_reason"] = str(exc)

    sections = {section: stories_by_section[section] for section in SECTIONS}
    return DailyDigest(
        digest_date=digest_date.isoformat(),
        generated_at=generated_at,
        model=model,
        sections=sections,
        feed_status=feed_status,
        usage=usage,
    )


def _merge_llm_stories(
    stories_by_section: dict[str, list[DigestStory]], output: LLMOutput
) -> dict[str, list[DigestStory]]:
    llm_by_url = {story.source_url: story for story in output.stories}
    merged: dict[str, list[DigestStory]] = {}
    for section, stories in stories_by_section.items():
        merged_section: list[DigestStory] = []
        for story in stories:
            llm_story = llm_by_url.get(story.source_url)
            if llm_story is None:
                merged_section.append(story)
            else:
                merged_section.append(story.model_copy(update={"lead": llm_story.lead, "rest": llm_story.rest}))
        merged[section] = merged_section
    return merged


def _build_llm_prompt(articles: list[Article]) -> str:
    payload = [
        {
            "source_url": article.url,
            "title": article.title,
            "excerpt": article.summary_text or article.raw_excerpt,
        }
        for article in articles
    ]
    return json.dumps(
        {
            "instructions": (
                "For each article below, write exactly one factual sentence split into lead "
                "(first six words) and rest (remainder), matched by source_url."
            ),
            "articles": payload,
            "response_schema": LLMOutput.model_json_schema(),
        },
        ensure_ascii=True,
    )
