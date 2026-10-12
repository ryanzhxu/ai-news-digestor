from __future__ import annotations

from datetime import UTC, datetime

from news_digest.schemas import DailyDigest, DigestStory, FeedConfig


def test_digest_story_round_trips_through_json():
    story = DigestStory(section="tech", sentence="OpenAI released GPT-5.2 Turbo with a 2x speed improvement.",
                         highlight="2x",
                         source_name="TechCrunch", source_url="https://techcrunch.com/x")
    digest = DailyDigest(digest_date="2026-10-11", generated_at=datetime.now(UTC),
                          model="gemini-2.5-flash", sections={"tech": [story]})
    reloaded = DailyDigest.model_validate_json(digest.model_dump_json())
    assert reloaded.sections["tech"][0].sentence == "OpenAI released GPT-5.2 Turbo with a 2x speed improvement."
    assert reloaded.sections["tech"][0].highlight == "2x"


def test_feed_config_defaults_have_no_exclusions():
    config = FeedConfig.model_validate({"id": "x", "name": "X", "url": "https://x.com/feed"})
    assert config.exclude_categories == []
    assert config.exclude_authors == []
    assert config.exclude_title_patterns == []


def test_feed_config_accepts_city_yaml_extra_fields():
    # city_feeds_guangzhou.yaml entries carry source_tier/category that no longer exist on FeedConfig
    config = FeedConfig.model_validate({"id": "x", "name": "X", "url": "https://x.com/feed",
                                         "source_tier": 2, "category": "secondary"})
    assert config.section is None
