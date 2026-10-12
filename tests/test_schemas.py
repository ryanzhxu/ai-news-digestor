from __future__ import annotations

from datetime import UTC, datetime

from news_digest.schemas import DailyDigest, DigestStory, FeedConfig


def test_digest_story_round_trips_through_json():
    story = DigestStory(section="tech", lead="OpenAI released GPT-5.2 Turbo",
                         rest="with a 2x inference speed improvement.",
                         source_name="TechCrunch", source_url="https://techcrunch.com/x")
    digest = DailyDigest(digest_date="2026-10-11", generated_at=datetime.now(UTC),
                          model="gemini-2.5-flash", sections={"tech": [story]})
    reloaded = DailyDigest.model_validate_json(digest.model_dump_json())
    assert reloaded.sections["tech"][0].lead == "OpenAI released GPT-5.2 Turbo"


def test_feed_config_accepts_city_yaml_extra_fields():
    # city_feeds_guangzhou.yaml entries carry source_tier/category that no longer exist on FeedConfig
    config = FeedConfig.model_validate({"id": "x", "name": "X", "url": "https://x.com/feed",
                                         "source_tier": 2, "category": "secondary"})
    assert config.section is None
