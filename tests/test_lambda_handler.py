from __future__ import annotations

import json
from datetime import UTC, datetime

from news_digest import lambda_handler
from news_digest.cli import RunResult
from news_digest.schemas import DailyDigest


def test_lambda_handler_success_path(monkeypatch) -> None:
    async def fake_run_once(settings, digest_date=None, no_send=False):
        digest = DailyDigest(
            digest_date="2026-05-22",
            generated_at=datetime(2026, 5, 22, 16, tzinfo=UTC),
            model="gemini-2.5-flash",
            feed_status={"fixture": "ok: 1 articles"},
        )
        return RunResult(
            digest=digest,
            output_paths={"json": "output/latest.json", "html": "output/latest.html", "txt": "output/latest.txt"},
            email_sent=True,
            storage_errors=[],
        )

    monkeypatch.setattr(lambda_handler, "run_once", fake_run_once)

    response = lambda_handler.handler({"date": "2026-05-22"}, None)
    body = json.loads(response["body"])

    assert response["statusCode"] == 200
    assert body["digest_date"] == "2026-05-22"
    assert body["email_sent"] is True
