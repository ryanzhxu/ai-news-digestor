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
confidence, or likelihood. Do not invent facts or use outside knowledge. Do not editorialize. Skip \
personal-advice columns, quotes-as-headlines, opinion pieces, and sports results; summarize only \
genuine news.

Also pick one short span from inside that sentence to highlight, copied verbatim (exact substring, \
same spelling and punctuation) from the sentence field. Choose in this priority order:
(1) a number, dollar amount, or percentage if the sentence has one.
(2) otherwise, if the sentence reports a concrete action someone took (acquired, fired, resigned, \
sued, banned, launched, pleaded guilty, and similar), the named person/company/place plus that \
action.
(3) otherwise, if the sentence reports a statement or speech act (said, announced, called for, \
warned, urged, confirmed, pledged, vowed, declared, and similar), highlight the substantive \
content of what was said - the stakes, consequence, deadline, or named event it refers to - NOT \
the "[person] + [reporting verb]" span. Only highlight the person+verb span if there is no \
substantive content after the reporting verb.
(4) otherwise a date or deadline.
If nothing in the sentence fits any of these, return an empty string for "highlight". The \
highlight must be 2-6 words and must never be the sentence's first word alone or the whole \
sentence.

Worked example for rule 3: sentence "Canadian Prime Minister Mark Carney delivered a Thanksgiving \
call for national unity one week ahead of Alberta's vote on secession." should highlight "national \
unity one week ahead of Alberta's vote on secession" (the actual news and stakes), not "Mark Carney \
delivered a Thanksgiving call" (just the attribution).

Return one entry per article, matched to that article's source_url, with fields "sentence" and \
"highlight". Return only valid JSON matching the requested schema."""


class LLMStory(BaseModel):
    source_url: str
    sentence: str
    highlight: str = ""


class LLMOutput(BaseModel):
    stories: list[LLMStory] = Field(default_factory=list)


_MIN_SENTENCE_LENGTH = 40
_MAX_FALLBACK_LENGTH = 280

# Priority order: money, then percentage, then a plain multi-digit number.
_HIGHLIGHT_PATTERNS = (
    re.compile(r"\$\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:billion|million|trillion|[BMT]))?", re.IGNORECASE),
    re.compile(r"\d+(?:\.\d+)?\s?%"),
    re.compile(r"\b\d[\d,]{2,}(?:\.\d+)?\b"),
)


def deterministic_sentence(article: Article) -> str:
    """Return the first sentence of the article's text, long enough to stand on its own."""
    text = (article.summary_text or article.raw_excerpt or article.title or "").strip()
    if not text:
        return ""

    search_start = 0
    while True:
        match = re.search(r"[.!?](?=\s|$)", text[search_start:])
        if match is None:
            return text[:_MAX_FALLBACK_LENGTH].strip()
        end = search_start + match.end()
        candidate = text[:end].strip()
        if len(candidate) >= _MIN_SENTENCE_LENGTH:
            return candidate
        search_start = end


def deterministic_highlight(sentence: str) -> str:
    """Pick a number/stat span to highlight; empty if the sentence has none."""
    for pattern in _HIGHLIGHT_PATTERNS:
        match = pattern.search(sentence)
        if match:
            return match.group(0).strip()
    return ""


def _deterministic_story(article: Article, section: str) -> DigestStory:
    sentence = deterministic_sentence(article)
    return DigestStory(
        section=section,
        sentence=sentence,
        highlight=deterministic_highlight(sentence),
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
                highlight = llm_story.highlight if llm_story.highlight in llm_story.sentence else ""
                merged_section.append(
                    story.model_copy(update={"sentence": llm_story.sentence, "highlight": highlight})
                )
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
                "For each article below, write exactly one factual sentence and pick a short "
                "highlight span inside it (a number/amount/percentage, else a named entity plus "
                "its action, else a date), matched by source_url."
            ),
            "articles": payload,
            "response_schema": LLMOutput.model_json_schema(),
        },
        ensure_ascii=True,
    )
