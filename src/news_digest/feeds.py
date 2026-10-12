from __future__ import annotations

from pathlib import Path

import yaml

from news_digest.schemas import FeedConfig

TIER_LABELS = {
    1: "Tier 1 / Primary source",
    2: "Tier 2 / Reputable secondary source",
    3: "Tier 3 / Aggregator or weak source",
}


def source_tier_label(tier: int) -> str:
    return TIER_LABELS.get(tier, f"Tier {tier}")


def load_feed_configs(path: Path) -> list[FeedConfig]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    feeds = data.get("feeds", [])
    if not isinstance(feeds, list) or not feeds:
        raise ValueError(f"No feeds configured in {path}")
    return [FeedConfig.model_validate(feed) for feed in feeds]
