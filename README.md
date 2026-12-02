# AI News Aggregator - Live Build Repository

This repository accompanies my 3-hour live coding session where I build a complete AI-powered news aggregator from scratch. This is a **private repository** containing valuable implementation details and deployment strategies used in production environments.

## Project Structure

This project is organized across three branches, each corresponding to a different phase of the build:

- **`master`** - Part 1: Local setup and core functionality
- **`deployment`** - Part 2: Deployment configuration and infrastructure
- **`deployment-final`** - Part 3: Final optimizations and production-ready changes

Each branch serves as an intermediate checkpoint, allowing you to reference the exact state of the codebase at any point during the video.

## Verify the workflow locally

1. From the repository root, install the locked Python dependencies with `uv sync --locked`.
2. Copy `app/example.env` to a new root-level `.env` using `Copy-Item app/example.env .env` if you don't already have one. Set `OPENROUTER_API_KEY`, `MY_EMAIL` (sender), and `DIGEST_RECIPIENT` (recipient). For Gmail SMTP, use the example host, port, and security settings and set `APP_PASSWORD` to the sender's app password. For another SMTP server, set `SMTP_HOST`, `SMTP_PORT`, and `SMTP_SECURITY` (`ssl` or `starttls`) according to its settings. A local unauthenticated SMTP test server can use `SMTP_SECURITY=none` with a blank `APP_PASSWORD`.
3. Start PostgreSQL and initialize the schema.

   ```powershell
   docker compose --env-file .env -f docker/docker-compose.yml up -d --wait
   uv run python -m app.database.create_tables
   ```

4. Run the sample-content tests, then run the application. The example looks back 72 hours and includes up to 5 stories. Running `main.py` without arguments uses 24 hours and up to 10 stories.

   ```powershell
   uv run python -m unittest discover -s tests -v
   uv run python main.py 72 5
   ```

5. Check the run summary and the configured inbox. Confirm that the plain-text and HTML email contain readable summaries and the original article or video links. If the window has no eligible stories, the run reports that email was skipped. If part of the run fails, check the named stage in the logs. A partial digest may still have been sent before the application exits with an error.

The Python application also accepts an existing `app/.env`. It checks environment variables first, then the root `.env`, then `app/.env`. For the OpenRouter key, blank values are skipped.

### First stable checkpoint

Include the entry point and application code (`main.py` and the source files under `app/`), the blank `app/example.env`, the PostgreSQL Compose file, `pyproject.toml`, `uv.lock`, `.python-version`, `.gitignore`, this README, and the tests under `tests/`. Keep the populated `.env`, credentials, virtual environments, database data, and logs out of the commit.

## Generate article digests separately

With PostgreSQL running and `OPENROUTER_API_KEY` set in your environment or `.env`, run:

```powershell
uv run python -m app.database.create_tables
uv run python -m app.services.process_digest --hours 24
```

The first command creates the tables or upgrades an existing `digests` table in place. Existing digests must refer to a row in their original source table for the upgrade to succeed. The second command processes undigested YouTube, OpenAI, and Anthropic items published in the selected window. It retrieves available source content and uses OpenRouter's free model router (`openrouter/free`) to generate summaries tailored to the interests in `app/profiles/user_profile.py`. If full content is unavailable, the agent uses the feed description or title.

The full daily pipeline uses the same OpenRouter key and free router to rank digests and write the email introduction.

Call `app.services.process_email.generate_email_digest(hours=24, top_n=10)` to build the structured daily digest without sending it. Run `uv run python -m unittest discover -s tests` to test the pipeline with sample content and mocked external services.

## Render deployment checklist

The local workflow runs on demand with Python and uses Docker Compose only for PostgreSQL. The Render Blueprint runs the same `main.py` in a Docker Cron Job. The job has no HTTP endpoint, runs at 03:30 UTC (09:00 India time), and uses the application's existing 24-hour window and ten-story limit. Render provisions a separate PostgreSQL 17 instance in Singapore. It injects the internal `DATABASE_URL`, and the container initializes the schema before running the pipeline. The database blocks public connections. See [Render Cron Jobs](https://render.com/docs/cronjobs), [the Blueprint reference](https://render.com/docs/blueprint-spec), and [internal PostgreSQL connection strings](https://render.com/tutorials/postgres-on-render/connection-strings).

Locally, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT`, and `POSTGRES_DB` still work. Leave `DATABASE_URL` unset when using the local Compose database. In production, Render supplies `DATABASE_URL` through the Blueprint. The Docker build only includes application source and dependency metadata.

1. Review `render.yaml` before applying it. Confirm the branch, Singapore region, daily schedule, paid 2 GB cron and 256 MB database plans, and 5 GB database storage against [Render pricing](https://render.com/pricing). Automatic Git deploys are disabled. Decide whether to start with an empty production database or arrange a separate migration of local data.
2. Have these values ready for the Blueprint prompts. Set `OPENROUTER_API_KEY`, `MY_EMAIL` (approved sender), `DIGEST_RECIPIENT`, and `APP_PASSWORD` (SMTP credential) in the Render dashboard. The Blueprint defaults to `SMTP_HOST=smtp.gmail.com`, `SMTP_PORT=465`, and `SMTP_SECURITY=ssl`. For a different provider, use its host and TLS settings. Add `SMTP_USERNAME` in the dashboard if it differs from the sender. Verify that the provider accepts the chosen credentials before enabling delivery. Render permits ports 465 and 587 on paid services. See [Render's SMTP rules](https://render.com/articles/can-i-send-email-over-smtp-from-render).
3. Before creating resources, run the commands below. The Docker build installs all locked production dependencies, including Docling, so the initial Linux build can be large. The image smoke test overrides its scheduled command and sends no email. Keep `.env` and all credentials out of Git and the image.

   ```powershell
   uv run python -m unittest discover -s tests -v
   render blueprints validate render.yaml
   docker build --platform linux/amd64 -t ai-news-aggregator:review .
   docker run --rm ai-news-aggregator:review python main.py --help
   ```

4. Only after approval, connect the reviewed branch as a Blueprint and verify the injected database URL is present without printing it. Use a test inbox for the first Trigger Run, review schema setup and job logs, and confirm the message includes the original article links. Review startup time and memory usage before relying on the schedule. See the [Render CLI validation reference](https://render.com/docs/cli-reference) and [manual cron runs](https://render.com/docs/cronjobs#manually-triggering-a-run).

## How This Video Works

This is a **live coding build**, not a traditional step-by-step tutorial. Here's what to expect:

- **Fast-paced development** - I code at my natural pace, leveraging AI tools extensively
- **AI-assisted workflow** - You won't see every code snippet or file generation in real-time
- **Real-world approach** - This condenses 20-40 hours of learning into a single session
- **Not cookie-cutter** - Unlike structured tutorials, this reflects how coding actually happens in practice

## How to Follow Along

### Recommended Approach (Maximum Learning)

1. **Clone this repository** before starting the video
2. **Keep a local copy ready** on your system as you code along
3. **Use intermediate checkpoints** - When I make major updates or run tests, pause and:
   - Reference the corresponding branch in this repository
   - Copy relevant code snippets into your project
   - Use AI coding assistants to help you reach the same checkpoint
4. **Iterate step-by-step** - Don't rush ahead. Ensure each phase works before moving forward
5. **Expect confusion** - Some parts will move fast and may not be immediately clear. This is where real learning happens

### Alternative Approach (Not Recommended)

You can skip ahead to the `deployment-final` branch and try to get everything working, but you'll miss the iterative problem-solving process that makes this valuable.

## Why This Approach?

Traditional tutorials show you the "right way" to do things. This video shows you the **real way** - with AI assistance, rapid iteration, debugging, and adapting on the fly. By following along and hitting the same checkpoints, you'll:

- Learn how to effectively leverage AI coding tools
- Understand the thought process behind architectural decisions
- Experience real-world development workflows
- Build muscle memory through hands-on practice

**The most valuable learning happens when you struggle, reference the code, and push through to the next checkpoint.**
