from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from news_digest.schemas import DailyDigest

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class StorageResult:
    local_paths: dict[str, Path]
    s3_keys: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def save_local_outputs(
    digest: DailyDigest,
    html_body: str,
    text_body: str,
    output_dir: Path,
) -> dict[str, Path]:
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": output_dir / "latest.json",
        "html": output_dir / "latest.html",
        "txt": output_dir / "latest.txt",
    }
    paths["json"].write_text(digest.model_dump_json(indent=2), encoding="utf-8")
    paths["html"].write_text(html_body, encoding="utf-8")
    paths["txt"].write_text(text_body, encoding="utf-8")

    dated_stem = f"ai-news-digest-{digest.digest_date}"
    (output_dir / f"{dated_stem}.json").write_text(digest.model_dump_json(indent=2), encoding="utf-8")
    (output_dir / f"{dated_stem}.html").write_text(html_body, encoding="utf-8")
    (output_dir / f"{dated_stem}.txt").write_text(text_body, encoding="utf-8")
    return paths


def save_to_s3(
    digest: DailyDigest,
    html_body: str,
    text_body: str,
    bucket: str,
    aws_region: str,
) -> list[str]:
    if not bucket:
        return []
    try:
        import boto3
    except Exception as exc:  # pragma: no cover - dependency is installed in normal runtime
        raise RuntimeError("boto3 is required for S3 storage") from exc

    client = boto3.client("s3", region_name=aws_region)
    objects = {
        "ai-news-digest/latest.json": (digest.model_dump_json(indent=2), "application/json"),
        "ai-news-digest/latest.html": (html_body, "text/html; charset=utf-8"),
        "ai-news-digest/latest.txt": (text_body, "text/plain; charset=utf-8"),
        f"ai-news-digest/archive/{digest.digest_date}.json": (
            digest.model_dump_json(indent=2),
            "application/json",
        ),
        f"ai-news-digest/archive/{digest.digest_date}.html": (html_body, "text/html; charset=utf-8"),
        f"ai-news-digest/archive/{digest.digest_date}.txt": (text_body, "text/plain; charset=utf-8"),
    }
    keys: list[str] = []
    for key, (body, content_type) in objects.items():
        client.put_object(
            Bucket=bucket,
            Key=key,
            Body=body.encode("utf-8"),
            ContentType=content_type,
        )
        keys.append(key)
    return keys


def store_outputs(
    digest: DailyDigest,
    html_body: str,
    text_body: str,
    output_dir: Path,
    bucket: str,
    aws_region: str,
) -> StorageResult:
    local_paths = save_local_outputs(digest, html_body, text_body, output_dir)
    errors: list[str] = []
    s3_keys: list[str] = []
    if bucket:
        try:
            s3_keys = save_to_s3(digest, html_body, text_body, bucket, aws_region)
        except Exception as exc:  # noqa: BLE001 - storage failure should not block email
            logger.exception("S3 storage failed")
            errors.append(str(exc))
    return StorageResult(local_paths=local_paths, s3_keys=s3_keys, errors=errors)
