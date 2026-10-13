from __future__ import annotations

from datetime import UTC, date, datetime

import pytest

from news_digest.gemini_client import GeminiResult
from news_digest.schemas import Article
from news_digest.summarize import (
    LLMOutput,
    LLMStory,
    build_daily_digest,
    deterministic_highlight,
    deterministic_sentence,
)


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
    assert digest.sections["tech"][0].sentence.startswith("OpenAI released GPT-5.2")
    assert digest.usage["model_skipped"] is True
    assert digest.top_story is None


def test_deterministic_sentence_handles_empty_excerpt():
    sentence = deterministic_sentence(_article("Just a title", summary_text=None, raw_excerpt=None))
    assert sentence  # falls back to (a prefix of) the title, never raises


@pytest.mark.parametrize(
    "text",
    [
        "U.S. Senate passed the funding bill in a 67-33 vote on Tuesday evening.",
        "Sen. Smith introduced a bill to increase funding for public schools statewide.",
        "Apple Inc. announced record quarterly earnings, beating analyst expectations by a wide margin.",
        "St. Louis city council approved a new budget for infrastructure projects this year.",
        "The No. 1 ranked team lost in the semifinals of the national tournament yesterday.",
    ],
)
def test_deterministic_sentence_does_not_truncate_at_abbreviations(text: str):
    sentence = deterministic_sentence(_article("Headline", summary_text=text))
    # The abbreviation-period bug used to cut the sentence off right after the
    # abbreviation (e.g. "U.S.", "Sen.", "Apple Inc.").
    assert sentence == text


def test_deterministic_sentence_skips_a_leading_question_for_a_later_statement():
    # The leading question is long enough (>40 chars) that the length check alone would have
    # accepted it -- only the explicit "not a question" check should skip past it.
    text = (
        "Why is BYD stock sliding today after a difficult quarter overall? "
        "Investors pointed to weaker-than-expected delivery numbers this month."
    )
    sentence = deterministic_sentence(_article("Headline", summary_text=text))
    assert sentence == text
    assert not sentence.endswith("?")


@pytest.mark.parametrize(
    ("sentence", "expected"),
    [
        ("Nvidia's market cap passed $4 trillion for the first time.", "$4 trillion"),
        ("The S&P 500 closed up 1.2% at a record high.", "1.2%"),
        ("The event drew 12,500 attendees over the weekend.", "12,500"),
        ("The company announced a new product line today.", ""),
    ],
)
def test_deterministic_highlight_picks_numbers_before_entities(sentence: str, expected: str):
    assert deterministic_highlight(sentence) == expected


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
                sentence="This story does not match any selected article.",
                highlight="does not match",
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
    assert digest.sections["tech"][0].sentence.startswith("OpenAI released GPT-5.2")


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
                sentence="OpenAI launched GPT-5.2 Turbo with 2x faster responses.",
                highlight="2x faster",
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
    assert story.sentence == "OpenAI launched GPT-5.2 Turbo with 2x faster responses."
    assert story.highlight == "2x faster"
    assert digest.usage["model_failed"] is False


@pytest.mark.anyio
async def test_build_daily_digest_drops_highlight_not_found_in_llm_sentence():
    article = _article(
        "OpenAI releases GPT-5.2 Turbo",
        summary_text="OpenAI released GPT-5.2 Turbo today. It is faster.",
    )
    fake_output = LLMOutput(
        stories=[
            LLMStory(
                source_url=article.url,
                sentence="OpenAI launched GPT-5.2 Turbo with faster responses.",
                highlight="2x faster",  # not actually present in the sentence above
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
    assert digest.sections["tech"][0].highlight == ""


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
    assert digest.sections["tech"][0].sentence.startswith("OpenAI released GPT-5.2")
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


@pytest.mark.anyio
async def test_build_daily_digest_sets_top_story_and_removes_it_from_its_section():
    articles = [
        _article("Story one", source_id="a", url="https://example.com/a"),
        _article("Story two", source_id="b", url="https://example.com/b"),
    ]
    fake_output = LLMOutput(
        stories=[
            LLMStory(source_url="https://example.com/a", sentence="Story one happened.", highlight=""),
            LLMStory(source_url="https://example.com/b", sentence="Story two happened.", highlight=""),
        ],
        top_story_url="https://example.com/b",
    )
    digest = await build_daily_digest(
        articles_by_section={"tech": articles, "political": [], "finance": []},
        feed_status={},
        digest_date=date(2026, 10, 11),
        model="gemini-test",
        gemini_client=_FakeGeminiClient(fake_output),
    )
    assert digest.top_story is not None
    assert digest.top_story.source_url == "https://example.com/b"
    assert [story.source_url for story in digest.sections["tech"]] == ["https://example.com/a"]


@pytest.mark.anyio
async def test_build_daily_digest_top_story_none_when_llm_returns_empty_string():
    article = _article("Story one", url="https://example.com/a")
    fake_output = LLMOutput(
        stories=[LLMStory(source_url="https://example.com/a", sentence="Story one happened.", highlight="")],
        top_story_url="",
    )
    digest = await build_daily_digest(
        articles_by_section={"tech": [article], "political": [], "finance": []},
        feed_status={},
        digest_date=date(2026, 10, 11),
        model="gemini-test",
        gemini_client=_FakeGeminiClient(fake_output),
    )
    assert digest.top_story is None
    assert len(digest.sections["tech"]) == 1


@pytest.mark.anyio
async def test_build_daily_digest_top_story_none_when_url_matches_nothing():
    article = _article("Story one", url="https://example.com/a")
    fake_output = LLMOutput(
        stories=[LLMStory(source_url="https://example.com/a", sentence="Story one happened.", highlight="")],
        top_story_url="https://example.com/does-not-exist",
    )
    digest = await build_daily_digest(
        articles_by_section={"tech": [article], "political": [], "finance": []},
        feed_status={},
        digest_date=date(2026, 10, 11),
        model="gemini-test",
        gemini_client=_FakeGeminiClient(fake_output),
    )
    assert digest.top_story is None
    assert len(digest.sections["tech"]) == 1
