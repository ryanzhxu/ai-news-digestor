from __future__ import annotations

import asyncio
import json
from datetime import date
from typing import Any

from news_digest.cli import run_once
from news_digest.config import Settings


def handler(event: dict[str, Any], context: object) -> dict[str, Any]:
    digest_date = None
    if isinstance(event, dict) and event.get("date"):
        digest_date = date.fromisoformat(str(event["date"]))

    result = asyncio.run(run_once(Settings(), digest_date=digest_date, no_send=False))
    status_code = 500 if result.email_error else 200
    return {
        "statusCode": status_code,
        "body": json.dumps(
            {
                "digest_date": result.digest.digest_date,
                "output_paths": result.output_paths,
                "email_sent": result.email_sent,
                "storage_errors": result.storage_errors,
                "email_error": result.email_error,
            }
        ),
    }
