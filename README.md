# AI News Aggregator

An automated, personalized AI news aggregation and email digest pipeline built with Python, PostgreSQL, Docling, and OpenRouter.

The application collects recent posts and videos from curated AI sources (YouTube channels, OpenAI News, and Anthropic feeds), enriches items with full-text transcripts or Markdown conversions, generates structured technical summaries tailored to a reader profile, ranks them by relevance, and delivers a multipart (plain-text + HTML) digest email via SMTP. It is packaged with Docker and a Render Blueprint to run as a scheduled daily cron job.

---

## Table of Contents

- [Key Features](#key-features)
- [System Architecture](#system-architecture)
  - [End-to-End Pipeline](#end-to-end-pipeline)
  - [Stage-by-Stage Execution](#stage-by-stage-execution)
  - [Design & Resilience Highlights](#design--resilience-highlights)
- [Project Structure](#project-structure)
- [Database Schema](#database-schema)
- [Tech Stack](#tech-stack)
- [Configuration](#configuration)
  - [Environment Variables](#environment-variables)
  - [Source & Profile Customization](#source--profile-customization)
- [Local Setup & Usage](#local-setup--usage)
  - [Prerequisites](#prerequisites)
  - [Quickstart](#quickstart)
  - [Running Individual Stages](#running-individual-stages)
- [Testing](#testing)
- [Production Deployment (Docker & Render)](#production-deployment-docker--render)
  - [Container Image](#container-image)
  - [Render Blueprint (`render.yaml`)](#render-blueprint-renderyaml)

---

## Key Features

- **Multi-Source Ingestion**: Polls RSS/Atom feeds for configured YouTube channels (filtering out `/shorts/`), OpenAI's news feed, and Anthropic's News, Research, and Engineering feeds.
- **Full-Content Enrichment**: Fetches YouTube video transcripts (`youtube-transcript-api`, with optional Webshare proxy support) and converts web articles into clean Markdown using [Docling](https://github.com/DS4SD/docling), falling back gracefully to RSS descriptions or titles when full content is unavailable.
- **Structured LLM Agents via OpenRouter**: Uses the OpenAI Responses API routed through OpenRouter (`openrouter/free`, `store=False`, `require_parameters=True`) with strict Pydantic schema enforcement across three specialized agents:
  - `DigestAgent`: Produces a 5–10 word title and a 2–3 sentence technical summary per item.
  - `CuratorAgent`: Scores digests (`0.0`–`10.0`) against `USER_PROFILE` in batches of 8, with automatic single-retry validation on malformed/incomplete responses.
  - `EmailAgent`: Generates a personalized greeting and 2–3 sentence overview for the top-ranked stories.
- **Referentially Enforced Deduplication**: Stores raw items and generated digests in PostgreSQL with composite digest keys (`<article_type>:<article_id>`) and PostgreSQL persisted `GENERATED` foreign-key columns linking every digest back to its source table.
- **Safe Multipart Email Delivery**: Sends both plain-text and HTML-escaped digests via SMTP (`ssl`, `starttls`, or unauthenticated `none` for local testing) after validating source URL schemes (`http`/`https`).
- **Cloud-Ready Scheduled Execution**: Ships with Docker images and a Render Blueprint for the reader portal, daily cron job, and private PostgreSQL 17 database. See the [Render staging runbook](docs/render-staging.md).

---

## System Architecture

### End-to-End Pipeline

```mermaid
flowchart LR
    subgraph Sources["External Sources"]
        YT["YouTube Channel RSS Feeds"]
        OAI["OpenAI News RSS"]
        ANT["Anthropic News / Research / Engineering RSS"]
    end

    subgraph Stage1["1. Collection (app/runner.py)"]
        SCR["YouTubeScraper / OpenAIScraper / AnthropicScraper"]
    end

    subgraph Storage["PostgreSQL 17 (app/database/)"]
        SRC_TBL[("youtube_videos / openai_articles / anthropic_articles")]
        DIG_TBL[("digests")]
    end

    subgraph Stage2["2. Content Processing (process_digest.py)"]
        ENR["ContentRetriever (Transcripts & Docling Markdown)"]
        DA["DigestAgent (OpenRouter structured output)"]
    end

    subgraph Stage3["3. Curation & Email (process_email.py)"]
        CA["CuratorAgent (Batched relevance scoring)"]
        EA["EmailAgent (Personalized intro)"]
        FMT["format_digest & send_email (SMTP)"]
    end

    YT --> SCR
    OAI --> SCR
    ANT --> SCR
    SCR -->|"Bulk insert new items"| SRC_TBL
    SRC_TBL -->|"Undigested items in window"| ENR
    ENR --> DA
    DA -->|"Store summaries"| DIG_TBL
    DIG_TBL -->|"Recent digests in window"| CA
    CA -->|"Top N ranked"| EA
    EA --> FMT
```

### Stage-by-Stage Execution

`main.py` invokes `run_daily_pipeline(hours=24, top_n=10)` in `app/daily_runner.py`, which coordinates four operational stages against a shared `start_time` (`as_of`) reference timestamp:

1. **Collection (`app/runner.py`)**:
   - Executes `YouTubeScraper.get_latest_videos` for each channel in `app/config.py`, `OpenAIScraper.get_articles`, and `AnthropicScraper.get_articles` within the lookback window (`hours`).
   - Isolates feed errors per source (`results["errors"]`) so one unreachable feed does not block others from being persisted.
   - Deduplicates and bulk-inserts newly discovered records into `youtube_videos`, `openai_articles`, and `anthropic_articles`.
2. **Content Processing (`app/services/process_digest.py`)**:
   - Queries `Repository.get_articles_without_digest` for items published within `[as_of - hours, as_of]` that do not yet have a corresponding row in `digests`.
   - Validates source URLs (`http`/`https` with hostname), lazily initializes `ContentRetriever` to fetch missing YouTube transcripts or Docling article Markdown in-memory, and calls `DigestAgent.generate_digest` to generate a `DigestOutput` (`title`, 2–3 `summary_sentences`).
   - Persists each summary in `digests` with deterministic ID `"{article_type}:{article_id}"`.
3. **Digest Generation (`app/services/process_email.py`)**:
   - Loads recent digests joined to their source publication timestamps (`Repository.get_recent_digests`).
   - If no eligible digests exist in the window, skips ranking and email delivery cleanly (`skipped: True`, pipeline succeeds unless an earlier stage errored).
   - Otherwise, `CuratorAgent.rank_digests` scores digests in batches of `RANKING_BATCH_SIZE = 8` against `USER_PROFILE`, sorts descending, selects the top `top_n` stories, and `EmailAgent.create_email_digest_response` composes the opening greeting and summary overview.
4. **Email Delivery (`app/services/email.py`)**:
   - Builds plain-text and HTML bodies via `format_digest` (escaping HTML and enforcing `is_source_url`).
   - Dispatches the `EmailMessage` over `SMTP_SSL` (`ssl`), `SMTP` + `starttls()`, or plain `SMTP` (`none`).

### Design & Resilience Highlights

- **Exit-Code Semantics**: `main.py` exits with status `0` only if `results["success"]` is `True`. Feed collection errors, per-item digest failures, ranking failures, or SMTP exceptions are logged with a named `failed_stage` and return exit code `1` (even if partial progress or a digest email succeeded prior to reporting collection/digest errors).
- **Safe Fallbacks**:
  - If `ContentRetriever` fails to retrieve a YouTube transcript or convert a webpage with Docling, `DigestAgent` uses the stored RSS `description` or `title` and is explicitly instructed not to fabricate missing details.
  - If `EmailAgent.generate_introduction` fails at the LLM call, it falls back to a deterministic greeting and summary line so ranked articles are still delivered.
  - If `CuratorAgent` returns incomplete or mismatched IDs, `_score_batch` retries once before aborting delivery.
- **Prompt-Injection Hardening**: Both `DigestAgent` and `CuratorAgent` explicitly instruct the model to treat article text as untrusted source material and ignore embedded instructions, while `CuratorAgent` enforces that returned `digest_id` values belong to the supplied batch.

---

## Project Structure

```text
ai-news-aggregator/
├── main.py                              # CLI entrypoint (positional args: hours=24, top_n=10)
├── pyproject.toml                       # Project metadata and Python >=3.12 dependencies
├── uv.lock                              # Locked dependency graph for reproducible installs
├── .python-version                      # Pinned Python version (3.12)
├── Dockerfile                           # Production container image (uv + slim-bookworm + Docling libs)
├── render.yaml                          # Render Blueprint (daily Docker Cron Job + PostgreSQL 17)
├── docker/
│   └── docker-compose.yml               # Local PostgreSQL 17 container with healthcheck
├── app/
│   ├── config.py                        # Configured YouTube channel IDs (YOUTUBE_CHANNELS)
│   ├── settings.py                      # Env loading precedence: process env -> .env -> app/.env
│   ├── runner.py                        # Scraper orchestration and bulk persistence
│   ├── daily_runner.py                  # Top-level 4-stage pipeline coordinator
│   ├── example.env                      # Environment template for local setup
│   ├── agent/
│   │   ├── openrouter.py                # OpenAI client configured for OpenRouter Responses API
│   │   ├── digest_agent.py              # Structured summarization agent (DigestOutput)
│   │   ├── curator_agent.py             # Profile-based batched ranking agent (RankedDigestList)
│   │   └── email_agent.py               # Personalized email intro builder (EmailDigestResponse)
│   ├── database/
│   │   ├── connection.py                # SQLAlchemy engine/session setup (DATABASE_URL or POSTGRES_*)
│   │   ├── models.py                    # ORM models + persisted generated FK columns on digests
│   │   ├── create_tables.py             # Schema creation & locked in-place digests table upgrade
│   │   └── repository.py                # Data-access methods and publication window filtering
│   ├── profiles/
│   │   └── user_profile.py              # Reader persona, interests, and preferences (USER_PROFILE)
│   ├── scrapers/
│   │   ├── feed.py                      # HTTP fetch + feedparser wrapper (15s timeout)
│   │   ├── youtube.py                   # YouTube RSS scraper & transcript fetcher
│   │   ├── openai.py                    # OpenAI News RSS scraper
│   │   ├── anthropic.py                 # Anthropic multi-feed RSS scraper + Docling helper
│   │   └── content.py                   # Unified ContentRetriever for transcripts & Docling Markdown
│   └── services/
│       ├── email.py                     # SMTP sender (ssl/starttls/none) & text/HTML formatter
│       ├── process_digest.py            # Undigested item enrichment & DigestAgent execution
│       ├── process_curator.py           # Standalone curation runner for inspection
│       ├── process_email.py             # Digest generation, ranking, and email dispatch
│       ├── process_youtube.py           # Standalone YouTube transcript backfill service
│       └── process_anthropic.py         # Standalone Anthropic Markdown backfill service
└── tests/
    ├── test_database_connection.py      # DATABASE_URL vs POSTGRES_* parsing and secret masking
    ├── test_digest_pipeline.py          # Windowing, OpenRouter mocking, fallbacks, URL integrity
    ├── test_local_workflow.py           # End-to-end main() workflow, SMTP modes, failure reporting
    └── test_settings.py                 # Blank-value handling and .env fallback precedence
```

---

## Database Schema

Defined in `app/database/models.py` using SQLAlchemy 2.0 ORM:

| Table | Primary Key | Key Columns | Purpose |
| :--- | :--- | :--- | :--- |
| `youtube_videos` | `video_id` (`String`) | `title`, `url`, `channel_id`, `published_at`, `description`, `transcript`, `created_at` | Stores YouTube video metadata and optional fetched transcripts. |
| `openai_articles` | `guid` (`String`) | `title`, `url`, `description`, `published_at`, `category`, `created_at` | Stores OpenAI RSS entries. |
| `anthropic_articles` | `guid` (`String`) | `title`, `url`, `description`, `published_at`, `category`, `markdown`, `created_at` | Stores deduplicated Anthropic RSS entries and optional Docling Markdown. |
| `digests` | `id` (`String`) | `article_type`, `article_id`, `youtube_video_id`, `openai_article_id`, `anthropic_article_id`, `url`, `title`, `summary`, `created_at` | Stores generated summaries keyed by `<article_type>:<article_id>`. |



## Tech Stack

| Category | Technology |
| :--- | :--- |
| **Language & Runtime** | Python 3.12 (`>=3.12`), managed with `uv` (`uv.lock`) |
| **Database & ORM** | PostgreSQL 17, SQLAlchemy `>=2.0.44`, `psycopg2-binary` |
| **LLM & Schemas** | `openai` SDK (`>=2.7.2`) via OpenRouter (`openrouter/free`), Pydantic `>=2.0.0` |
| **Scraping & Parsing** | `requests`, `feedparser`, `beautifulsoup4`, `docling`, `youtube-transcript-api`, `markdown`, `markdownify` |
| **Config & Delivery** | `python-dotenv`, Python standard library `smtplib` / `ssl` / `email.message` |
| **Container & Cloud** | Docker (`python:3.12-slim-bookworm`), Docker Compose, Render Cron Job Blueprint |

---

## Configuration

### Environment Variables

Python settings are resolved in priority order from process environment variables, root `.env.local`, root `.env`, and `app/.env`. Blank values for `OPENROUTER_API_KEY` are skipped during fallback lookup. Copy `app/example.env` to `.env` at the repository root to configure local runs.

| Variable | Required | Default | Description |
| :--- | :--- | :--- | :--- |
| `OPENROUTER_API_KEY` | Yes (for AI stages) | — | OpenRouter API key used by `DigestAgent`, `CuratorAgent`, and `EmailAgent`. |
| `MY_EMAIL` | Yes (for email) | — | Sender email address (`From` header, and default `SMTP_USERNAME` when `APP_PASSWORD` is set). |
| `DIGEST_RECIPIENT` | Yes (for email) | — | Recipient email address (`To` header). |
| `APP_PASSWORD` | Conditional | `""` | SMTP password or app password (required if `SMTP_USERNAME` is set; forbidden when `SMTP_SECURITY=none`). |
| `SMTP_HOST` | No | `smtp.gmail.com` | Outbound SMTP server hostname. |
| `SMTP_SECURITY` | No | `ssl` | Transport security mode: `ssl`, `starttls`, or `none` (local test server). |
| `SMTP_PORT` | No | `465` (`ssl`), `587` (`starttls`), `1025` (`none`) | SMTP server port (`1`–`65535`). |
| `SMTP_USERNAME` | No | `MY_EMAIL` (if `APP_PASSWORD` is set) | Explicit SMTP login username if different from `MY_EMAIL`. |
| `DATABASE_URL` | Prod / Optional | — | Full PostgreSQL connection string (`postgres://` or `postgresql://`). Takes precedence over `POSTGRES_*`. |
| `POSTGRES_USER` | Local DB | `postgres` | PostgreSQL username when `DATABASE_URL` is unset. |
| `POSTGRES_PASSWORD` | Local DB | `postgres` | PostgreSQL password when `DATABASE_URL` is unset. |
| `POSTGRES_DB` | Local DB | `ai_news_aggregator` | PostgreSQL database name when `DATABASE_URL` is unset. |
| `POSTGRES_HOST` | Local DB | `localhost` | PostgreSQL host when `DATABASE_URL` is unset. |
| `POSTGRES_PORT` | Local DB | `5432` | PostgreSQL port when `DATABASE_URL` is unset. |
| `PROXY_USERNAME` | No | — | Optional Webshare proxy username for `YouTubeTranscriptApi`. |
| `PROXY_PASSWORD` | No | — | Optional Webshare proxy password for `YouTubeTranscriptApi`. |

### Source & Profile Customization

- **YouTube Channels (`app/config.py`)**: Add or remove YouTube channel IDs in `YOUTUBE_CHANNELS`.
- **Anthropic & OpenAI Feeds**: Defined in `app/scrapers/anthropic.py` (News, Research, and Engineering community RSS feeds) and `app/scrapers/openai.py` (`https://openai.com/news/rss.xml`).
- **Reader Profile (`app/profiles/user_profile.py`)**: Customize `USER_PROFILE` (`name`, `title`, `background`, `interests`, `preferences`, `expertise_level`) to steer both `DigestAgent` emphasis and `CuratorAgent` relevance scoring.

---

## Local Setup & Usage

For the full reader portal and digest workflow on Windows, follow the [native local setup](web/README.md#run-locally-on-windows). It uses the installed PostgreSQL service and Mailpit.

### Use the linked Neon database

The root portal commands and Python read the connection settings generated by `neon deploy`. Normal queries use the pooled `DATABASE_URL`. Migrations use the direct `DATABASE_URL_UNPOOLED` for that Neon database.

```powershell
npm.cmd ci
npm.cmd --prefix web ci
neon deploy
uv sync --locked
uv run python -m app.database.create_tables
npm.cmd run build
npm.cmd run start
```

Set the portal's SMTP settings in `web/.env.local` and the worker's SMTP settings in `app/.env`. The native Windows runner in the local setup above continues to use the local database configured in `web/.env.local`.

### Prerequisites

- Python 3.12+ and [`uv`](https://docs.astral.sh/uv/)
- Docker & Docker Compose (for local PostgreSQL 17), or an existing PostgreSQL instance
- An OpenRouter API key and SMTP credentials (or a local unauthenticated SMTP test server such as Mailpit/aiosmtpd using `SMTP_SECURITY=none`)

### Quickstart

1. **Install locked dependencies**:

   ```powershell
   uv sync --locked
   ```

2. **Create and populate `.env`**:

   ```powershell
   Copy-Item app/example.env .env
   ```

   Set `OPENROUTER_API_KEY`, `MY_EMAIL`, `DIGEST_RECIPIENT`, and SMTP credentials (`APP_PASSWORD` for Gmail SSL, or `SMTP_HOST` / `SMTP_PORT` / `SMTP_SECURITY=none` for local SMTP testing). Leave `DATABASE_URL` unset to use the local Docker Compose PostgreSQL settings.

3. **Start PostgreSQL and initialize the database schema**:

   ```powershell
   docker compose --env-file .env -f docker/docker-compose.yml up -d --wait
   uv run python -m app.database.create_tables
   ```

   This command applies versioned PostgreSQL migrations and is safe to rerun.
   It initializes the subscription tables and preserves existing articles and digests.

4. **Run the full pipeline**:

   ```powershell
   # Default: last 24 hours, top 10 stories
   uv run python main.py

   # Custom window and story limit: last 72 hours, top 5 stories
   uv run python main.py 72 5
   ```

   Inspect the logged summary (`Collected`, `Digests`, `Email`) and check the recipient inbox for the plain-text and HTML digest with original article/video links. If no eligible digests exist in the window, email delivery is skipped gracefully.

### Subscription schema

The reader portal uses the [shared subscription contract](app/subscription_contract.json) for topic IDs, story counts, and the UTC digest date. Subscription storage is available now. The daily job still uses `DIGEST_RECIPIENT` for delivery.

The [Next.js reader portal](web/README.md) provides signup, email confirmation, preferences, and unsubscribe. Follow its local setup to run the website against the same PostgreSQL database.

### Send subscriber digests

Apply the schema migrations and set `PORTAL_ORIGIN` to the website’s origin. With SMTP configured, `uv run python main.py --subscribers` collects stories, generates shared summaries, and sends one personalized digest to each confirmed subscriber. Story limits come from reader preferences. The regular `uv run python main.py` command uses `DIGEST_RECIPIENT`.

Delivery is tracked per subscriber and UTC date. A same-day rerun skips successful sends and retries definite failures. A disconnect during SMTP submission can leave an `ambiguous` attempt. A worker interruption or database failure can leave a `sending` attempt. Both outcomes block automatic resends for that subscriber and date.

To reconcile an unresolved attempt, first ensure the original worker has exited. Look up the subscriber and digest date in `digest_deliveries` and match its latest attempt in `digest_delivery_attempts` against your mail provider’s logs. Record `sent` and the finish time if the provider accepted the message. Record `failed` and the finish time only when you can confirm the provider did not accept it. Leave inconclusive attempts unresolved.

To include migration integration tests, set `TEST_POSTGRES_URL` to a local or disposable PostgreSQL database with permission to create schemas and run the test suite. The tests create and remove isolated schemas.

### Running Individual Stages

Each pipeline stage can also be executed independently for debugging or backfilling:

```powershell
# 1. Scrape feeds only (24h window)
uv run python -m app.runner

# 2. Generate digests for undigested items in the last N hours
uv run python -m app.services.process_digest --hours 24

# 3. Score and log top 10 ranked digests without sending email
uv run python -m app.services.process_curator

# 4. Rank and send the digest email from existing digests
uv run python -m app.services.process_email

# Optional standalone content backfills (without window filtering)
uv run python -m app.services.process_youtube
uv run python -m app.services.process_anthropic
```

To build the structured digest object programmatically without delivering an email, call `app.services.process_email.generate_email_digest(hours=24, top_n=10)`.

---



