from __future__ import annotations

import argparse
import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date

from news_digest.city_digest import CitySection, build_city_section
from news_digest.config import Settings, resolve_project_path
from news_digest.emailer import send_digest_email
from news_digest.feeds import load_feed_configs
from news_digest.gemini_client import GeminiClient
from news_digest.ingest import FeedIngestError, IngestResult, fetch_articles, validate_feeds
from news_digest.logging_setup import setup_logging
from news_digest.render import render_html, render_text
from news_digest.schemas import DailyDigest, FeedConfig
from news_digest.storage import store_outputs
from news_digest.summarize import build_daily_digest

logger = logging.getLogger(__name__)

Fetcher = Callable[[list[FeedConfig], float, int], Awaitable[IngestResult]]


@dataclass(frozen=True)
class RunResult:
    digest: DailyDigest
    output_paths: dict[str, str]
    email_sent: bool
    storage_errors: list[str]
    city_section: CitySection | None = None
    top_city_sections: list[CitySection] | None = None
    bottom_city_sections: list[CitySection] | None = None
    email_error: str | None = None


async def run_once(
    settings: Settings,
    digest_date: date | None = None,
    no_send: bool = False,
    feed_configs: list[FeedConfig] | None = None,
    fetcher: Fetcher = fetch_articles,
    gemini_client: GeminiClient | None = None,
) -> RunResult:
    setup_logging(settings.log_level)
    digest_date = digest_date or date.today()
    feeds = (
        feed_configs
        if feed_configs is not None
        else load_feed_configs(resolve_project_path(settings.rss_feeds_file))
    )
    ingest_result = await fetcher(
        feeds,
        settings.request_timeout_seconds,
        settings.max_articles_per_feed,
    )

    if gemini_client is None and settings.gemini_api_key_value:
        gemini_client = GeminiClient(
            api_key=settings.gemini_api_key_value,
            model=settings.gemini_model,
            timeout_seconds=settings.request_timeout_seconds + 25,
        )

    digest = await build_daily_digest(
        articles=ingest_result.articles,
        feed_status=ingest_result.feed_status,
        digest_date=digest_date,
        model=settings.gemini_model,
        gemini_client=gemini_client,
    )
    city_section: CitySection | None = None
    top_city_sections: list[CitySection] = []
    bottom_city_sections: list[CitySection] = []
    if settings.hong_kong_ttp_section_enabled:
        try:
            hk_section = await build_city_section(
                city_name_cn="香港高才通（TTPS）追踪",
                city_feeds_file=resolve_project_path(settings.hong_kong_ttp_feeds_file),
                timeout_seconds=settings.request_timeout_seconds,
                max_articles_per_feed=settings.max_articles_per_feed,
                max_stories=settings.city_max_stories,
                model=settings.gemini_model,
                gemini_client=None,
                keyword_pattern=r"(高才通|TTPS|Top Talent Pass|Hong Kong)",
                prompt_focus="重点关注香港高才通（TTPS）相关进展、资格、政策变化、续签与落地信息。",
            )
            if hk_section is not None:
                top_city_sections.append(hk_section)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Hong Kong TTPS section generation failed", extra={"error": str(exc)})

    if settings.guangzhou_section_enabled:
        try:
            gz_section = await build_city_section(
                city_name_cn="广州本地新闻（中文）",
                city_feeds_file=resolve_project_path(settings.guangzhou_feeds_file),
                timeout_seconds=settings.request_timeout_seconds,
                max_articles_per_feed=settings.max_articles_per_feed,
                max_stories=settings.city_max_stories,
                model=settings.gemini_model,
                gemini_client=None,
                keyword_pattern=r"(广州|Guangzhou|穗)",
                prompt_focus="聚焦广州本地动态、民生、产业、交通与政策。",
            )
            if gz_section is not None:
                bottom_city_sections.append(gz_section)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Guangzhou section generation failed", extra={"error": str(exc)})

    if settings.city_section_enabled:
        try:
            city_section = await build_city_section(
                city_name_cn=settings.city_name_cn,
                city_feeds_file=resolve_project_path(settings.city_feeds_file),
                timeout_seconds=settings.request_timeout_seconds,
                max_articles_per_feed=settings.max_articles_per_feed,
                max_stories=settings.city_max_stories,
                model=settings.gemini_model,
                gemini_client=None,
            )
        except Exception as exc:  # noqa: BLE001 - city section must never break core digest flow
            logger.warning("City section generation failed", extra={"error": str(exc)})
            city_section = None

    if city_section is not None:
        bottom_city_sections.append(city_section)
    html_body = render_html(
        digest,
        top_city_sections=top_city_sections,
        bottom_city_sections=bottom_city_sections,
    )
    text_body = render_text(
        digest,
        top_city_sections=top_city_sections,
        bottom_city_sections=bottom_city_sections,
    )
    storage = store_outputs(
        digest=digest,
        html_body=html_body,
        text_body=text_body,
        output_dir=resolve_project_path(settings.output_dir),
        bucket=settings.digest_s3_bucket,
        aws_region=settings.aws_region,
    )

    email_sent = False
    email_error = None
    if settings.send_email and not no_send:
        try:
            message_id = send_digest_email(
                digest=digest,
                html_body=html_body,
                text_body=text_body,
                sender=settings.email_sender,
                recipient=settings.email_recipient,
                aws_region=settings.aws_region,
            )
            email_sent = True
            logger.info("Digest email sent", extra={"message_id": message_id})
        except Exception as exc:  # noqa: BLE001 - CLI should report after saving output
            logger.exception("Digest email failed")
            email_error = str(exc)

    return RunResult(
        digest=digest,
        output_paths={name: str(path) for name, path in storage.local_paths.items()},
        email_sent=email_sent,
        storage_errors=storage.errors,
        city_section=city_section,
        top_city_sections=top_city_sections,
        bottom_city_sections=bottom_city_sections,
        email_error=email_error,
    )


async def validate_feeds_once(settings: Settings) -> dict[str, str]:
    setup_logging(settings.log_level)
    feeds = load_feed_configs(resolve_project_path(settings.rss_feeds_file))
    return await validate_feeds(feeds, settings.request_timeout_seconds)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ai-news-digestor")
    subparsers = parser.add_subparsers(dest="command", required=True)

    run_parser = subparsers.add_parser("run", help="Fetch feeds, build the digest, and save outputs")
    run_parser.add_argument("--date", dest="digest_date", help="Digest date in YYYY-MM-DD format")
    run_parser.add_argument("--no-send", action="store_true", help="Render and store without SES email")

    demo_parser = subparsers.add_parser(
        "demo-live",
        help="Fetch configured free RSS feeds, render outputs, and print a short demo summary",
    )
    demo_parser.add_argument("--date", dest="digest_date", help="Digest date in YYYY-MM-DD format")

    subparsers.add_parser("validate-feeds", help="Probe configured RSS feed URLs")
    return parser


def format_demo_summary(result: RunResult) -> str:
    lines = [
        f"AI News Digest demo for {result.digest.digest_date}",
        "",
        "Feed status:",
    ]
    lines.extend(f"- {feed_id}: {status}" for feed_id, status in result.digest.feed_status.items())
    lines.extend(["", "Top stories:"])
    for index, story in enumerate(result.digest.top_stories, start=1):
        claim = story.claims[0] if story.claims else None
        fact_check = (
            f", risk {claim.risk_label} ({claim.risk_score:.2f}), "
            f"{claim.sources_checked} source(s) checked"
            if claim
            else ""
        )
        lines.append(
            f"{index}. {story.title} "
            f"[confidence {story.confidence_label} ({story.confidence:.2f}){fact_check}]"
        )
    lines.extend(
        [
            "",
            f"Wrote JSON: {result.output_paths['json']}",
            f"Wrote HTML: {result.output_paths['html']}",
            f"Wrote text: {result.output_paths['txt']}",
        ]
    )
    if result.storage_errors:
        lines.extend(["", "Storage warnings:"])
        lines.extend(f"- {error}" for error in result.storage_errors)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = Settings()

    if args.command == "validate-feeds":
        statuses = asyncio.run(validate_feeds_once(settings))
        for feed_id, status in statuses.items():
            print(f"{feed_id}: {status}")
        return 0 if all(status.startswith("ok:") for status in statuses.values()) else 1

    if args.command == "run":
        digest_date = date.fromisoformat(args.digest_date) if args.digest_date else None
        try:
            result = asyncio.run(run_once(settings, digest_date=digest_date, no_send=args.no_send))
        except FeedIngestError as exc:
            print(f"Digest failed: {exc}")
            for feed_id, status in exc.feed_status.items():
                print(f"{feed_id}: {status}")
            return 1
        except Exception as exc:  # noqa: BLE001 - CLI should surface a concise failure
            print(f"Digest failed: {exc}")
            return 1

        print(f"Wrote JSON: {result.output_paths['json']}")
        print(f"Wrote HTML: {result.output_paths['html']}")
        print(f"Wrote text: {result.output_paths['txt']}")
        if result.storage_errors:
            print("Storage warnings:")
            for error in result.storage_errors:
                print(f"- {error}")
        if result.email_error:
            print(f"Email failed after outputs were saved: {result.email_error}")
            return 1
        return 0

    if args.command == "demo-live":
        digest_date = date.fromisoformat(args.digest_date) if args.digest_date else None
        try:
            result = asyncio.run(run_once(settings, digest_date=digest_date, no_send=True))
        except FeedIngestError as exc:
            print(f"Demo failed: {exc}")
            for feed_id, status in exc.feed_status.items():
                print(f"{feed_id}: {status}")
            return 1
        except Exception as exc:  # noqa: BLE001 - CLI should surface a concise failure
            print(f"Demo failed: {exc}")
            return 1

        print(format_demo_summary(result))
        return 0

    parser.error("Unknown command")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
