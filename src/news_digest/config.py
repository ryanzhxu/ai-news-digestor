from __future__ import annotations

from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: SecretStr | None = None
    gemini_model: str = "gemini-2.5-flash"
    rss_feeds_file: Path = Path("feeds.yaml")
    city_section_enabled: bool = False
    city_feeds_file: Path = Path("city_feeds_sihui.yaml")
    city_name_cn: str = "四会（肇庆）"
    city_max_stories: int = Field(default=5, ge=1, le=20)
    hong_kong_ttp_section_enabled: bool = False
    hong_kong_ttp_feeds_file: Path = Path("city_feeds_hongkong_ttps.yaml")
    guangzhou_section_enabled: bool = False
    guangzhou_feeds_file: Path = Path("city_feeds_guangzhou.yaml")
    email_sender: str = ""
    email_recipient: str = ""
    aws_region: str = "us-west-2"
    digest_s3_bucket: str = ""
    send_email: bool = False
    log_level: str = "INFO"
    output_dir: Path = Path("output")
    request_timeout_seconds: float = Field(default=20, gt=0)
    max_articles_per_feed: int = Field(default=15, ge=1, le=100)

    @property
    def gemini_api_key_value(self) -> str | None:
        if self.gemini_api_key is None:
            return None
        value = self.gemini_api_key.get_secret_value().strip()
        return value or None


def resolve_project_path(path: Path) -> Path:
    if path.is_absolute():
        return path
    return Path.cwd() / path
