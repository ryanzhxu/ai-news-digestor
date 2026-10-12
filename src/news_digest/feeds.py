from __future__ import annotations

from pathlib import Path

import yaml

from news_digest.schemas import FeedConfig


def load_feed_configs(path: Path) -> list[FeedConfig]:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    feeds = data.get("feeds", [])
    if not isinstance(feeds, list) or not feeds:
        raise ValueError(f"No feeds configured in {path}")
    return [FeedConfig.model_validate(feed) for feed in feeds]
