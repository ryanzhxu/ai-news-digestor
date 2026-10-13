from __future__ import annotations

from datetime import UTC, datetime

from news_digest.city_digest import CitySection
from news_digest.render import render_html, render_text
from news_digest.schemas import DailyDigest, DigestStory

_SECTION_STORIES: dict[str, list[tuple[str, str, str, str]]] = {
    "tech": [
        (
            "OpenAI released GPT-5.2 Turbo with a 2x inference speed improvement.",
            "2x inference speed",
            "TechCrunch",
            "https://techcrunch.com/openai-gpt-5-2-turbo",
        ),
        ("Apple confirmed on-device Siri is coming in iOS 20.", "iOS 20", "The Verge", "https://theverge.com/apple-on-device-siri"),
        (
            "Nvidia passed $4 trillion in market cap for the first time.",
            "$4 trillion",
            "Ars Technica",
            "https://arstechnica.com/nvidia-4-trillion",
        ),
        ("Meta released Llama 5 with improved reasoning benchmarks.", "Llama 5", "Wired", "https://wired.com/meta-llama-5"),
        ("Amazon unveiled a new AI chip aimed at reducing inference costs.", "", "Reuters", "https://reuters.com/amazon-ai-chip"),
    ],
    "political": [
        ("Senate passed the funding bill in a 67-33 vote.", "67-33 vote", "The Hill", "https://thehill.com/senate-funding-bill"),
        (
            "White House set a new tariff schedule effective Nov 1.",
            "Nov 1",
            "BBC",
            "https://bbc.com/new-tariff-schedule",
        ),
        ("A federal judge blocked the order on immigration enforcement.", "", "Al Jazeera", "https://aljazeera.com/judge-blocked-order"),
        ("Governor signed the new budget ahead of the fiscal deadline.", "", "AP", "https://apnews.com/governor-signed-budget"),
        ("An election oversight board formed to review ballot procedures.", "", "NPR", "https://npr.org/election-oversight-board"),
    ],
    "finance": [
        (
            "The S&P 500 hit a record high, closing up 1.2%.",
            "1.2%",
            "CNBC",
            "https://cnbc.com/sp500-record-high",
        ),
        ("The Fed held rates steady at 4.25%-4.50%.", "4.25%-4.50%", "MarketWatch", "https://marketwatch.com/fed-held-rates-steady"),
        ("Tesla fell 6% after missing delivery estimates.", "6%", "CNBC", "https://cnbc.com/tesla-fell-6-percent"),
        ("Oil prices climbed 3% on supply concerns.", "3%", "Bloomberg", "https://bloomberg.com/oil-prices-climbed"),
        ("Bank earnings beat estimates across major lenders.", "", "WSJ", "https://wsj.com/bank-earnings-beat-estimates"),
    ],
}


def _digest(stories_per_section: int = 1, top_story: DigestStory | None = None) -> DailyDigest:
    sections: dict[str, list[DigestStory]] = {}
    for section, stories in _SECTION_STORIES.items():
        sections[section] = [
            DigestStory(
                section=section,
                sentence=sentence,
                highlight=highlight,
                source_name=source_name,
                source_url=source_url,
            )
            for sentence, highlight, source_name, source_url in stories[:stories_per_section]
        ]
    return DailyDigest(
        digest_date="2026-10-11",
        generated_at=datetime(2026, 10, 11, 9, tzinfo=UTC),
        model="gemini-2.5-flash",
        top_story=top_story,
        sections=sections,
        feed_status={"techcrunch": "ok: 5 articles"},
    )


def _city_section() -> CitySection:
    return CitySection(
        city_name_cn="广州",
        generated_at=datetime(2026, 10, 11, 8, tzinfo=UTC),
        summaries_cn=["广州地铁新线路开通，覆盖多个新区。"],
        source_urls=["https://example.cn/guangzhou-metro"],
        feed_status={"guangzhou_gov": "ok: 1 articles"},
        model_used="gemini-2.5-flash",
        model_failed=False,
    )


def test_render_html_shows_each_section_with_accent_color_and_source() -> None:
    digest = _digest()  # tech/political/finance sections, one DigestStory each
    html = render_html(digest)
    assert "#2b6cb0" in html and "#c53030" in html and "#2f855a" in html
    assert "OpenAI released GPT-5.2 Turbo with a" in html
    assert "TechCrunch" in html


def test_render_html_bolds_only_the_highlight_not_the_whole_sentence() -> None:
    html = render_html(_digest())
    assert "<b>2x inference speed</b>" in html
    # Regression guard: the whole-sentence-bold design was tried and rejected
    # (no visual hierarchy) — only the highlight span should be wrapped in <b>.
    assert "<b>OpenAI released GPT-5.2 Turbo with a 2x inference speed improvement.</b>" not in html
    assert "improvement." in html


def test_render_html_renders_plain_when_no_highlight() -> None:
    html = render_html(_digest(stories_per_section=5))
    assert "Amazon unveiled a new AI chip aimed at reducing inference costs." in html


def test_render_html_includes_dark_mode_meta() -> None:
    assert 'name="color-scheme" content="light dark"' in render_html(_digest())


def test_render_html_includes_dark_mode_css_overrides() -> None:
    html = render_html(_digest())
    assert "@media (prefers-color-scheme: dark)" in html
    # Section accent-bar colors must stay the same in dark mode.
    assert html.count("#2b6cb0") >= 1 and html.count("#c53030") >= 1 and html.count("#2f855a") >= 1


def test_render_html_source_link_has_44px_tap_target() -> None:
    html = render_html(_digest())
    assert ".cap a" in html
    # Tap target: 12px top/bottom padding + 20px line-height = 44px effective height.
    assert "padding: 12px 0" in html
    assert "line-height: 20px" in html
    assert "text-decoration: underline" in html


def test_render_html_stays_well_under_gmail_clip_threshold() -> None:
    digest = _digest(stories_per_section=5)  # 15 stories total
    assert len(render_html(digest).encode("utf-8")) < 90_000


def test_render_html_with_city_section_still_inserts_at_anchor() -> None:
    html = render_html(_digest(), bottom_city_sections=[_city_section()])
    assert "广州本地新闻" in html


def test_render_html_handles_empty_section_without_crashing() -> None:
    digest = _digest()
    digest.sections["finance"] = []
    html = render_html(digest)
    assert "Finance" in html
    assert "#2f855a" in html


def test_render_text_includes_sections_sources_and_city_sections() -> None:
    text = render_text(
        _digest(),
        top_city_sections=[_city_section()],
        bottom_city_sections=[_city_section()],
    )
    assert "OpenAI released GPT-5.2 Turbo with a 2x inference speed improvement." in text
    assert "(TechCrunch)" in text
    assert "广州本地新闻" in text


def _top_story() -> DigestStory:
    return DigestStory(
        section="political",
        sentence="A ceasefire was signed ending the three-year conflict.",
        highlight="three-year conflict",
        source_name="BBC News",
        source_url="https://bbc.com/ceasefire-signed",
    )


def test_render_html_shows_top_story_banner_above_sections() -> None:
    html = render_html(_digest(top_story=_top_story()))
    assert "Top Story" in html
    assert "<b>three-year conflict</b>" in html
    assert html.index("Top Story") < html.index("Tech")


def test_render_html_omits_top_story_banner_when_absent() -> None:
    html = render_html(_digest())
    assert "Top Story" not in html


def test_render_text_includes_top_story_first() -> None:
    text = render_text(_digest(top_story=_top_story()))
    assert "TOP STORY: A ceasefire was signed ending the three-year conflict. (BBC News)" in text
    assert text.index("TOP STORY") < text.index("Tech")
