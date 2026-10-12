from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from news_digest.gemini_client import GeminiResult
from news_digest.schemas import Article
from news_digest.summarize import LLMOutput, LLMStory, build_daily_digest, deterministic_lead_rest


def _article(
    title: str,
    source_id: str = "techcrunch",
    summary_text: str | None = None,
    raw_excerpt: str | None = None,
    url: str | None = None,
) -> Article:
    slug = title.replace(" ", "-")
    return Article(
        id=f"{source_id}-{slug}",
        title=title,
        url=url or f"https://example.com/{source_id}/{slug}",
        source_id=source_id,
        source_name=source_id.title(),
        section="tech",
        published_at=datetime(2026, 10, 11, 12, tzinfo=UTC),
        summary_text=summary_text,
        raw_excerpt=raw_excerpt,
    )


class _FakeGeminiClient:
    def __init__(self, output: LLMOutput) -> None:
        self._output = output

    async def generate_structured(self, prompt, output_model, system_instruction=None):
        return GeminiResult(data=self._output, usage={"total_tokens": 42})


@pytest.mark.anyio
async def test_build_daily_digest_without_gemini_uses_deterministic_sentences():
    digest = await build_daily_digest(
        articles_by_section={
            "tech": [
                _article(
                    "OpenAI releases GPT-5.2 Turbo",
                    summary_text="OpenAI released GPT-5.2 Turbo today. It is faster.",
                )
            ],
            "political": [],
            "finance": [],
        },
        feed_status={"techcrunch": "ok: 1 articles"},
        digest_date=date(2026, 10, 11),
        model="none",
        gemini_client=None,
    )
    assert digest.sections["tech"][0].lead.startswith("OpenAI released GPT-5.2")
    assert digest.usage["model_skipped"] is True


def test_deterministic_lead_rest_handles_empty_excerpt():
    lead, rest = deterministic_lead_rest(_article("Just a title", summary_text=None, raw_excerpt=None))
    assert lead  # falls back to (a prefix of) the title, never raises


@pytest.mark.anyio
async def test_build_daily_digest_ignores_llm_story_for_unknown_url():
    article = _article(
        "OpenAI releases GPT-5.2 Turbo",
        summary_text="OpenAI released GPT-5.2 Turbo today. It is faster.",
    )
    fake_output = LLMOutput(
        stories=[
            LLMStory(
                source_url="https://example.com/not-a-real-article",
                lead="This story does not",
                rest="match any selected article.",
            )
        ]
    )
    digest = await build_daily_digest(
        articles_by_section={"tech": [article], "political": [], "finance": []},
        feed_status={"techcrunch": "ok: 1 articles"},
        digest_date=date(2026, 10, 11),
        model="gemini-test",
        gemini_client=_FakeGeminiClient(fake_output),
    )
    # kept deterministic fallback, not dropped or crashed
    assert digest.sections["tech"][0].lead.startswith("OpenAI released GPT-5.2")


@pytest.mark.anyio
async def test_build_daily_digest_merges_llm_story_by_matching_url():
    article = _article(
        "OpenAI releases GPT-5.2 Turbo",
        summary_text="OpenAI released GPT-5.2 Turbo today. It is faster.",
    )
    fake_output = LLMOutput(
        stories=[
            LLMStory(
                source_url=article.url,
                lead="OpenAI launched GPT-5.2",
                rest="Turbo with faster responses.",
            )
        ]
    )
    digest = await build_daily_digest(
        articles_by_section={"tech": [article], "political": [], "finance": []},
        feed_status={"techcrunch": "ok: 1 articles"},
        digest_date=date(2026, 10, 11),
        model="gemini-test",
        gemini_client=_FakeGeminiClient(fake_output),
    )
    story = digest.sections["tech"][0]
    assert story.lead == "OpenAI launched GPT-5.2"
    assert story.rest == "Turbo with faster responses."
    assert digest.usage["model_failed"] is False


@pytest.mark.anyio
async def test_build_daily_digest_falls_back_when_gemini_raises():
    article = _article(
        "OpenAI releases GPT-5.2 Turbo",
        summary_text="OpenAI released GPT-5.2 Turbo today. It is faster.",
    )

    class _RaisingGeminiClient:
        async def generate_structured(self, prompt, output_model, system_instruction=None):
            raise RuntimeError("boom")

    digest = await build_daily_digest(
        articles_by_section={"tech": [article], "political": [], "finance": []},
        feed_status={"techcrunch": "ok: 1 articles"},
        digest_date=date(2026, 10, 11),
        model="gemini-test",
        gemini_client=_RaisingGeminiClient(),
    )
    assert digest.sections["tech"][0].lead.startswith("OpenAI released GPT-5.2")
    assert digest.usage["model_failed"] is True
    assert "boom" in digest.usage["fallback_reason"]


@pytest.mark.anyio
async def test_build_daily_digest_preserves_section_order_and_limits_to_five():
    articles = [
        _article(f"Story number {i}", source_id=f"source{i}", url=f"https://example.com/story-{i}")
        for i in range(7)
    ]
    digest = await build_daily_digest(
        articles_by_section={"tech": articles, "political": [], "finance": []},
        feed_status={},
        digest_date=date(2026, 10, 11),
        model="none",
        gemini_client=None,
    )
    assert list(digest.sections.keys()) == ["tech", "political", "finance"]
    assert len(digest.sections["tech"]) == 5
