from __future__ import annotations

from datetime import UTC, datetime

from news_digest.schemas import DailyDigest
from news_digest.storage import save_local_outputs, store_outputs


def _digest() -> DailyDigest:
    return DailyDigest(
        digest_date="2026-05-26",
        generated_at=datetime(2026, 5, 26, 12, tzinfo=UTC),
        model="none",
        top_stories=[],
        sections={},
        unverified_watchlist=[],
        feed_status={"fixture": "ok: 1 articles"},
    )


def test_save_local_outputs_writes_latest_and_dated_files(tmp_path) -> None:
    paths = save_local_outputs(_digest(), "<html>digest</html>", "digest text", tmp_path)

    assert paths["json"] == tmp_path / "latest.json"
    assert paths["html"] == tmp_path / "latest.html"
    assert paths["txt"] == tmp_path / "latest.txt"
    assert (tmp_path / "latest.json").exists()
    assert (tmp_path / "latest.html").read_text(encoding="utf-8") == "<html>digest</html>"
    assert (tmp_path / "ai-news-digest-2026-05-26.txt").read_text(encoding="utf-8") == "digest text"


def test_store_outputs_keeps_local_files_when_s3_fails(tmp_path, monkeypatch) -> None:
    def fail_s3(*args: object, **kwargs: object) -> list[str]:
        raise RuntimeError("simulated s3 outage")

    monkeypatch.setattr("news_digest.storage.save_to_s3", fail_s3)

    result = store_outputs(
        digest=_digest(),
        html_body="<html>digest</html>",
        text_body="digest text",
        output_dir=tmp_path,
        bucket="demo-bucket",
        aws_region="us-west-2",
    )

    assert (tmp_path / "latest.json").exists()
    assert result.s3_keys == []
    assert result.errors == ["simulated s3 outage"]
