# Morning Brief

Standalone Python project that fetches Tech, Political, and Finance RSS feeds, deduplicates articles, summarizes each story in one fact-only sentence, renders a daily "Morning Brief" digest designed to be read on an iPhone, and can send it through Amazon SES from AWS Lambda.

## What It Does

- Fetches 14 configurable RSS feeds from `feeds.yaml`, grouped into three sections: Tech, Political, and Finance. Some feeds filter out specific categories, authors, or title patterns at ingestion (see below) to keep non-news content (sports results, lifestyle pieces, advice columns) out of the digest.
- Normalizes and deduplicates articles, then selects the top stories per section.
- Summarizes each selected story into exactly one fact-only sentence via a single batched Gemini call.
- Falls back to deterministic summaries when Gemini is unavailable.
- Renders a mobile-first, single-column HTML email with a colored accent bar per section.
- Writes `output/latest.json`, `output/latest.html`, and `output/latest.txt`.
- Optionally sends HTML and plain text email with Amazon SES.
- Optionally archives outputs to S3.

## Current Default Feeds

14 sources grouped by section. A feed entry can carry `exclude_categories`, `exclude_authors`, and/or
`exclude_title_patterns` (regex) to drop non-news items at ingestion — see `feeds.yaml` for the exact
values.

**Tech**
- TechCrunch: `https://techcrunch.com/feed/`
- Ars Technica: `https://feeds.arstechnica.com/arstechnica/index`
- The Verge: `https://www.theverge.com/rss/index.xml`
- Wired Business: `https://www.wired.com/feed/category/business/latest/rss`
- Wired Security: `https://www.wired.com/feed/category/security/latest/rss` (Wired's general feed and its
  Gear/Culture verticals were dropped — they carry lifestyle/beauty content unrelated to tech news)
- Engadget: `https://www.engadget.com/rss.xml` (excludes the `Reviews`/`Buying Guides` categories and
  titles starting with "How to"/"Don't"/"Here's"/"Why" -- Engadget's firehose is mostly how-to and
  buying-guide content, same pattern as Wired's general feed)

Hacker News was tried here and removed: its RSS items for link posts carry no article excerpt at all
(just link/points/comment metadata), and HN's own submission guidelines explicitly define its front page
as curated for intellectual curiosity rather than news ("if they'd cover it on TV news, it's probably
off-topic") — structurally the wrong kind of source for a one-fact-per-story news digest.

**Political**
- BBC News: `http://feeds.bbci.co.uk/news/world/rss.xml`
- NPR: `https://feeds.npr.org/1001/rss.xml`
- Politico: `https://rss.politico.com/politics-news.xml`
- The Hill: `https://thehill.com/feed/`
- Al Jazeera: `https://www.aljazeera.com/xml/rss/all.xml` (excludes the `Sport` and `Show Types`
  categories — Al Jazeera has no narrower politics-only feed, so sports results are filtered out
  client-side instead)

**Finance**
- MarketWatch: `https://www.marketwatch.com/rss/topstories` (excludes the "Quentin Fottrell" byline —
  MarketWatch's Moneyist personal-finance advice column, not market news)
- CNBC Business: `https://www.cnbc.com/id/10000664/device/rss/rss.html`
- Investing.com: `https://www.investing.com/rss/news.rss` (excludes titles matching `^Trading Day:` — a
  recurring Reuters roundup column syndicated with an empty body)

Replace or add feeds in `feeds.yaml` as needed.

**NPR ToS caveat:** NPR's terms of service technically restrict using their content to train or feed AI systems. This digest summarizes NPR headlines/snippets with Gemini for personal, non-commercial use. That's a conscious, accepted risk for a personal tool, not a blocker — but it's worth stating plainly here.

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

`demo-live` is the quickest interview/demo path: it fetches the configured free RSS feeds, writes local outputs, skips email, and prints the top stories per section.

## Configuration

Environment variables are loaded from `.env` locally and Lambda environment variables in AWS.

`.env` is a plain text file with no extension. It is read by the app at runtime and should stay uncommitted.

```env
GEMINI_API_KEY=
GEMINI_MODEL=gemini-flash-latest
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

Guangzhou and Hong Kong TTP city sections exist in the code (`city_feeds_guangzhou.yaml`, `city_feeds_hongkong_ttps.yaml`) but are currently disabled — their call sites are commented out in `cli.py`. To re-enable one, uncomment its block in `cli.py` and set the matching flag:

```env
HONG_KONG_TTP_SECTION_ENABLED=false
HONG_KONG_TTP_FEEDS_FILE=city_feeds_hongkong_ttps.yaml
GUANGZHOU_SECTION_ENABLED=false
GUANGZHOU_FEEDS_FILE=city_feeds_guangzhou.yaml
CITY_MAX_STORIES=5
```

These city modules are separate from the main Tech/Political/Finance summarization path. If city feeds fail or match no city stories, the core digest remains unchanged and still completes normally.

Free-tier friendly defaults:

- `GEMINI_MODEL=gemini-flash-latest`
- `MAX_ARTICLES_PER_FEED=8`
- `REQUEST_TIMEOUT_SECONDS=20`
- One scheduled run per day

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
