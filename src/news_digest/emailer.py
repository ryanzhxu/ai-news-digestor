from __future__ import annotations

from news_digest.schemas import DailyDigest


class EmailDeliveryError(RuntimeError):
    pass


def email_subject(digest: DailyDigest) -> str:
    return f"Morning Brief - {digest.digest_date}"


def send_digest_email(
    digest: DailyDigest,
    html_body: str,
    text_body: str,
    sender: str,
    recipient: str,
    aws_region: str,
) -> str:
    if not sender or not recipient:
        raise EmailDeliveryError("EMAIL_SENDER and EMAIL_RECIPIENT are required when sending email")
    try:
        import boto3
    except Exception as exc:  # pragma: no cover - dependency is installed in normal runtime
        raise EmailDeliveryError("boto3 is required for SES email delivery") from exc

    client = boto3.client("ses", region_name=aws_region)
    response = client.send_email(
        Source=f'"Morning Brief" <{sender}>',
        Destination={"ToAddresses": [recipient]},
        Message={
            "Subject": {"Data": email_subject(digest), "Charset": "UTF-8"},
            "Body": {
                "Text": {"Data": text_body, "Charset": "UTF-8"},
                "Html": {"Data": html_body, "Charset": "UTF-8"},
            },
        },
    )
    return response.get("MessageId", "")
