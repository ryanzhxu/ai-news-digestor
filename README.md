# AI News Digestor

Standalone Python project that fetches AI RSS feeds, deduplicates articles, scores source confidence, flags unverified claims, renders a daily digest, and can send it through Amazon SES from AWS Lambda.

## What It Does

- Fetches five configurable RSS feeds from `feeds.yaml`.
- Normalizes and deduplicates articles.
- Applies deterministic fact-checking rules for source tier, source-count corroboration, weak claims, age, and conflicts.
- Adds confidence and risk labels based on source quality and how many independent sources corroborate a story.
- Uses Gemini structured output when `GEMINI_API_KEY` is configured.
- Falls back to deterministic summaries when Gemini is unavailable.
- Writes `output/latest.json`, `output/latest.html`, and `output/latest.txt`.
- Optionally sends HTML and plain text email with Amazon SES.
- Optionally archives outputs to S3.

## Current Default Feeds

Validated during implementation:

- OpenAI News: `https://openai.com/news/rss.xml`
- Google AI Blog: `https://blog.google/innovation-and-ai/technology/ai/rss/`
- Google DeepMind Blog: `https://deepmind.google/blog/rss.xml`
- Hugging Face Blog: `https://huggingface.co/blog/feed.xml`
- TechCrunch AI: `https://techcrunch.com/category/artificial-intelligence/feed/`

The brief’s Anthropic default, `https://www.anthropic.com/news/rss.xml`, returned `404` during validation, so the default config uses Hugging Face’s official blog feed instead. Replace or add feeds in `feeds.yaml` as needed.

## Local Setup

```bash
cd /Users/ryan.xu/Developer/ryan-projects/ai-news-digestor
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python -m news_digest.cli validate-feeds
python -m news_digest.cli demo-live
python -m news_digest.cli run --no-send
pytest
ruff check .
```

`SEND_EMAIL=false` or `--no-send` renders and stores files without sending email.

`demo-live` is the quickest interview/demo path: it fetches the configured free RSS feeds, writes local outputs, skips email, and prints the top stories with confidence, risk, and source-check counts.

## Configuration

Environment variables are loaded from `.env` locally and Lambda environment variables in AWS.

`.env` is a plain text file with no extension. It is read by the app at runtime and should stay uncommitted.

```env
GEMINI_API_KEY=
GEMINI_MODEL=gemini-2.5-flash
RSS_FEEDS_FILE=feeds.yaml
EMAIL_SENDER=verified-sender@example.com
EMAIL_RECIPIENT=your-email@example.com
AWS_REGION=us-west-2
DIGEST_S3_BUCKET=
SEND_EMAIL=false
LOG_LEVEL=INFO
OUTPUT_DIR=output
REQUEST_TIMEOUT_SECONDS=20
MAX_ARTICLES_PER_FEED=8
```

Gemini is optional for local runs. Without a key, the digest still renders using deterministic summaries and marks `model_skipped=true` in the JSON output. If Gemini fails at runtime, the digest falls back and marks `model_failed=true`.

Optional isolated city section (Sihui/Zhaoqing, Chinese-only):

```env
CITY_SECTION_ENABLED=true
CITY_FEEDS_FILE=city_feeds_sihui.yaml
CITY_NAME_CN=四会（肇庆）
CITY_MAX_STORIES=5
```

This city module is separate from the main AI-news summarization path. If city feeds fail or match no city stories, the core AI digest remains unchanged and still completes normally.

Free-tier friendly defaults:

- `GEMINI_MODEL=gemini-2.5-flash`
- `MAX_ARTICLES_PER_FEED=8`
- `REQUEST_TIMEOUT_SECONDS=20`
- One scheduled run per day

## Confidence And Risk

Each claim includes:

```text
confidence
confidence_label
risk_score
risk_label
sources_checked
corroborating_sources
support_level
unverified
```

Confidence starts from source tier, rises when more independent sources corroborate the story, and falls for single-source, stale, rumor-like, or conflicting reports. Risk is the inverse of confidence, so a well-corroborated story trends lower risk.

## AWS Deployment

You can deploy with plain AWS CLI using the helper script in `scripts/deploy_aws.sh`.

```bash
cd /Users/ryan.xu/Developer/ryan-projects/ai-news-digestor
chmod +x scripts/deploy_aws.sh
export AWS_REGION=us-west-2
export GEMINI_API_KEY=your_key
export EMAIL_SENDER=verified-sender@example.com
export EMAIL_RECIPIENT=your-email@example.com
export DIGEST_S3_BUCKET=your-bucket-name
./scripts/deploy_aws.sh
```

The SAM template is still available in `deploy/template.yaml` if you prefer SAM workflows.

After deployment, set `GEMINI_API_KEY` securely. For production, prefer AWS Secrets Manager or an encrypted Lambda environment variable. Verify the SES sender and recipient in the same AWS region while SES is in sandbox mode.

The default schedule is `cron(0 14 * * ? *)`, which is 14:00 UTC. Adjust `ScheduleExpression` for your desired local morning send time.

## Output Contract

The dashboard or another consumer can read:

```text
output/latest.json
```

or, when S3 is enabled:

```text
s3://<bucket>/ai-news-digest/latest.json
```

The digest project owns scheduling, email, and archive storage. It does not import the finance dashboard, IBKR, API, DB, or frontend packages.

## Troubleshooting

- If all feeds fail, the run exits nonzero and does not send a misleading empty digest.
- If one feed fails, the digest continues and records the failure in `feed_status`.
- If SES fails, local and S3 outputs are still written before the CLI returns nonzero.
- If S3 fails, email can still send and the storage warning is logged.
- Unit tests use fixtures and do not hit the live network.
