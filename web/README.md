# Reader portal

The Next.js application uses the PostgreSQL schema installed by the Python application. The web service handles signup and preferences. The Python job handles the daily digest.

## Run locally on Windows

1. Start your installed PostgreSQL service and create a local database named `ai_news_aggregator` if it does not already exist. Install Python dependencies and web dependencies from the repository root.

   ```powershell
   uv sync --locked
   npm.cmd --prefix web ci
   ```

2. If `web/.env.local` is missing, copy `web/.env.example` to it. Set `DATABASE_URL` using your PostgreSQL login. The local runner passes this same URL to the Python migrations and digest worker. Keep the example's local SMTP settings. Put Mailpit on your `PATH` or set `MAILPIT_EXE` to the extracted executable. The runner also detects the existing per-user installation in `%LOCALAPPDATA%\ai-news-aggregator\mailpit`.
3. Run these commands from the repository root.

   ```powershell
   node web/scripts/local.cjs start
   node web/scripts/local.cjs status
   ```

   `start` checks the PostgreSQL connection, applies any missing migrations, and starts Mailpit and the portal if needed. Open `http://localhost:3000` or the exact origin in `PORTAL_ORIGIN`. Sign up there and confirm through the Mailpit inbox at `http://127.0.0.1:8025`. When the runner starts either service, its output goes to `.local/`.

4. Set `OPENROUTER_API_KEY` in `app/.env` and run a digest cycle after you confirm a test subscriber. The worker uses the portal's local SMTP settings, so the digest appears in Mailpit.

   ```powershell
   node web/scripts/local.cjs digest
   ```

For foreground development, you can start Next.js from `web/` with `npm.cmd run dev` after applying the migrations and starting Mailpit.

Production requires an HTTPS public origin. On Render, set `BREVO_API_KEY` to a Brevo API key with transactional email send access and `MY_EMAIL` to the verified sender address. The portal uses Brevo over HTTPS when the key is set. The portal uses SMTP when the key is blank. The Python digest worker has its own SMTP settings.

Protect query strings on the email-link route from access logs and analytics because they contain single-use credentials. The Docker image applies migrations at startup before launching Next.js. Leave the Render Docker Command field empty to use the image's startup command.

Signup confirmation links expire in one hour. Management links expire in 15 minutes and open a 30-minute preferences session. The portal limits requests to three per address and 60 across the service per hour. Limits are shared across web instances through PostgreSQL.

## Checks

- `npm run typecheck` checks TypeScript.
- `npm run build` builds the production application.
- `npm test` runs unit tests. To include the PostgreSQL and HTTP workflow test, set `TEST_POSTGRES_URL` to an isolated database with the Python migrations applied and run the production build first. Set `TEST_PYTHON` to the absolute path of the project's Python interpreter to run the scheduled two-inbox workflow too. The workflow uses local SMTP capture and deterministic feed and model fixtures.
