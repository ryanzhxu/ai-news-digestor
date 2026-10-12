from __future__ import annotations

from datetime import UTC, datetime

from news_digest.fact_check import build_claims, confidence_label
from news_digest.schemas import Article


def _article(
    title: str,
    source_id: str,
    source_tier: int,
    summary: str | None = None,
) -> Article:
    return Article(
        id=f"{source_id}-{abs(hash(title))}",
        title=title,
        url=f"https://example.com/{source_id}/{abs(hash(title))}",
        source_id=source_id,
        source_name=source_id.title(),
        source_tier=source_tier,
        published_at=datetime(2026, 5, 22, 12, tzinfo=UTC),
        summary_text=summary,
    )


def test_single_source_tier_two_claim_is_unverified() -> None:
    article = _article(
        "Startup reportedly plans benchmark-leading AI model",
        "secondary",
        2,
        "The startup reportedly plans a benchmark-leading model, according to unnamed sources.",
    )

    claim = build_claims([article], datetime(2026, 5, 22, 16, tzinfo=UTC))[0]

    assert claim.unverified is True
    assert claim.support_level == "unverified"
    assert claim.confidence < 0.55
    assert claim.sources_checked == 1
    assert claim.corroborating_sources == 0
    assert claim.risk_score > 0.45


def test_primary_source_claim_is_verified_by_primary_source() -> None:
    article = _article(
        "OpenAI releases a new agent safety report",
        "openai",
        1,
        "OpenAI published a new agent safety report with evaluation details.",
    )

    claim = build_claims([article], datetime(2026, 5, 22, 16, tzinfo=UTC))[0]

    assert claim.unverified is False
    assert claim.support_level == "verified_by_primary_source"
    assert confidence_label(claim.confidence) == "Medium"
    assert claim.sources_checked == 1


def test_cross_source_support_reduces_unverified_flag() -> None:
    first = _article("Regulators publish guidance for AI model disclosures", "source_a", 2)
    second = _article("Regulators publish AI model disclosure guidance", "source_b", 2)

    claim = build_claims([first, second], datetime(2026, 5, 22, 16, tzinfo=UTC))[0]

    assert claim.unverified is False
    assert claim.support_level == "cross_source_supported"
    assert claim.confidence >= 0.70
    assert claim.sources_checked == 2
    assert claim.corroborating_sources == 1


def test_more_sources_raise_confidence_and_lower_risk() -> None:
    two_source_claim = build_claims(
        [
            _article("Regulator publishes AI model disclosure guidance", "source_a", 2),
            _article("AI model disclosure guidance published by regulator", "source_b", 2),
        ],
        datetime(2026, 5, 22, 16, tzinfo=UTC),
    )[0]
    three_source_claim = build_claims(
        [
            _article("Regulator publishes AI model disclosure guidance", "source_a", 2),
            _article("AI model disclosure guidance published by regulator", "source_b", 2),
            _article("Regulator publishes AI model disclosure guidance", "source_c", 2),
        ],
        datetime(2026, 5, 22, 16, tzinfo=UTC),
    )[0]

    assert three_source_claim.sources_checked == 3
    assert three_source_claim.confidence > two_source_claim.confidence
    assert three_source_claim.risk_score < two_source_claim.risk_score
