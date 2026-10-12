from __future__ import annotations

from datetime import UTC, datetime

from news_digest.city_digest import CitySection
from news_digest.render import render_html, render_text
from news_digest.schemas import Claim, DailyDigest, DigestStory


def _digest() -> DailyDigest:
    claim = Claim(
        text="OpenAI published a safety report.",
        article_ids=["a1"],
        support_level="verified_by_primary_source",
        confidence=0.7,
        risk_score=0.3,
        risk_label="Low",
        sources_checked=2,
        corroborating_sources=1,
        unverified=False,
        notes="primary-source coverage present",
    )
    story = DigestStory(
        title="OpenAI releases a new agent safety report",
        why_it_matters="It affects safety review practices.",
        bullets=["OpenAI published the report.", "Developers can review evaluation details."],
        category="Research",
        source_tier_label="Tier 1 / Primary source",
        confidence=0.7,
        confidence_label="Medium",
        unverified=False,
        source_urls=["https://example.com/openai-agent-safety-report"],
        claims=[claim],
    )
    return DailyDigest(
        digest_date="2026-05-22",
        generated_at=datetime(2026, 5, 22, 16, tzinfo=UTC),
        model="gemini-2.5-flash",
        top_stories=[story],
        sections={"Research": [story]},
        unverified_watchlist=[],
        feed_status={"openai_news": "ok: 1 articles"},
    )


def test_render_html_and_text() -> None:
    digest = _digest()

    html = render_html(digest)
    text = render_text(digest)

    assert "OpenAI releases a new agent safety report" in html
    assert "Sources checked: 2" in html
    assert "Risk: Low (0.30)" in text
    assert "Fact check: 2 source(s) checked, 1 corroborating source(s)" in text
    assert "https://example.com/openai-agent-safety-report" in html
    assert "Source Notes" in text
    assert "openai_news: ok: 1 articles" in text


def test_render_with_optional_city_section() -> None:
    digest = _digest()
    city_section = CitySection(
        city_name_cn="四会（肇庆）",
        generated_at=datetime(2026, 5, 27, 8, tzinfo=UTC),
        summaries_cn=[
            "四会发布新的产业协同计划：当地园区将推进配套升级。",
            "肇庆交通优化方案公布：四会周边通勤效率有望改善。",
        ],
        source_urls=["https://example.cn/a", "https://example.cn/b"],
        feed_status={"zhaoqing_gov": "ok: 2 articles"},
        model_used="gemini-2.5-flash",
        model_failed=False,
    )

    html = render_html(digest, city_section=city_section)
    text = render_text(digest, city_section=city_section)

    assert "四会（肇庆）本地新闻（中文）" in html
    assert "四会（肇庆）本地新闻（中文）" in text
    assert "四会发布新的产业协同计划" in text
