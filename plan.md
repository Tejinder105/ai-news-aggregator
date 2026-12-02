# AI News Aggregator reader portal

The code is on GitHub. Deployment is a future milestone. The proposed first release gives readers a public website where they subscribe, confirm their email, choose AI topics and a story count, and unsubscribe. The existing Python job collects stories once each day and sends a separate digest to each confirmed reader.

## Architecture

| Component | Responsibility |
| --- | --- |
| Next.js App Router, React, TypeScript | Render the signup and preferences pages. Handle subscription requests and email-link actions on the server. |
| PostgreSQL | Store subscription state, preferences, articles, shared summaries, and delivery history. Python migrations own the schema used by both applications. |
| Python worker | Collect and enrich sources, generate shared summaries, rank them for individual readers through OpenRouter, and deliver multipart email through SMTP. |
| Render | Run the public Next.js service and the scheduled Python worker against the same private database. Keep credentials in service environment variables. |

## Implementation sequence

Each milestone should land as a separately tested change. The paths below identify existing files to extend and proposed locations for new code.

### 1. Establish the subscription data model

**Problem.** The current workflow reads one recipient from configuration and one reader profile from Python. It has nowhere to store subscription consent or individual preferences.

**Change.** Introduce versioned migrations and tables for subscribers, topic selections, email-action tokens, and delivery attempts. Enforce one subscriber per normalized address and one logical delivery per subscriber and digest date. Track pending, active, and unsubscribed states. Only confirmed subscriptions are eligible for delivery. Define the topic identifiers, allowed story counts, and delivery date convention shared by TypeScript and Python.

**Files.** Extend `app/database/models.py` and `app/database/repository.py`. Add `migrations/` and migration configuration. Account for the existing schema bootstrap in `app/database/create_tables.py` and `Dockerfile`.

**Verify.** On PostgreSQL 17, test a fresh database and an upgrade from the current schema with existing articles and digests. Test unique addresses, isolated preferences, and compatibility with the current single-recipient job.

### 2. Build the website and passwordless subscription flow

**Problem.** Readers currently have no public entry point or way to control their subscription.

**Change.** Add a Next.js application under `web/`. The signup page accepts an email, interests, and a story count. Send a confirmation link through SMTP. Let readers request a fresh management link to edit preferences or unsubscribe. Keep tokens random, purpose-specific, expiring, and hashed in storage. Opening a link displays a page. A form submission performs the change, so an email scanner visiting the link cannot consume a token or unsubscribe a reader. Rate-limit email requests and return the same public response for new and existing addresses.

**Files.** Add pages and server actions or route handlers under `web/app/`, server-only database and email helpers under `web/lib/`, and tests under `web/tests/`.

**Verify.** Test the complete signup and confirmation flow, editing preferences, unsubscribe, and resubscription with fresh confirmation. Cover duplicate signup, expired or reused links, cross-reader access, email previews, and failed confirmation delivery. Check form labels, keyboard navigation, and mobile layouts.

### 3. Generate shared summaries and personalize the selection

**Problem.** The current summarizer uses a fixed reader profile. Reusing those summaries for everyone would carry that reader’s preferences into other people’s digests.

**Change.** In subscriber mode, generate one neutral factual summary per source item. Store it separately from historical personalized digests. Build the ranking input from each reader’s saved interests, apply their story limit, and generate their introduction using their selected stories. Carry original URLs from the database into the email.

**Files.** Extend `app/agent/digest_agent.py`, `app/agent/curator_agent.py`, `app/agent/email_agent.py`, `app/services/process_digest.py`, `app/services/process_email.py`, and the database models, repository, and migrations.

**Verify.** Use two readers with different interests and story limits against the same fixture feed. Assert each item is summarized once, ranking receives the correct profile, each message contains the expected stories and links, and historical personalized summaries cannot enter the shared pool. Test empty feeds and model failures with mocked responses.

### 4. Isolate delivery and make retries safe

**Problem.** The sender reads a single recipient from the environment. A run can send an email and subsequently report a collection or processing failure, making an automatic resend risky.

**Change.** Add an explicit subscriber delivery mode. Pass the intended recipient to the sender and render that reader’s management and unsubscribe links. Claim a delivery record before sending and recheck subscription status before the SMTP call. Track successful sends, definite failures, and ambiguous outcomes separately. If a connection drops after submission or the worker exits before recording success, retain the attempt for reconciliation. Continue processing other readers when one delivery fails.

**Files.** Extend `app/daily_runner.py`, `app/services/email.py`, `app/services/process_email.py`, `app/settings.py`, and the delivery repository. Keep the existing single-recipient mode available during rollout.

**Verify.** Test simultaneous workers, same-day reruns, SMTP refusal, ambiguous acceptance, and a reader unsubscribing between selection and send. Assert successful deliveries are skipped on retry, one failure does not block other recipients, and every message contains only its recipient’s address and links. Run the existing Python suite in single-recipient mode as a regression check.

### 5. Deploy to staging and verify the daily workflow

**Problem.** The repository contains a Render blueprint for a cron job and database. The reader portal also needs a public web service, a public URL for email links, and a coordinated schema upgrade.

**Change.** Add the Next.js web service to the blueprint. Configure the database, SMTP credentials, and public origin per service. Provide OpenRouter credentials to the Python worker. Apply migrations before activating subscriber delivery. Use one daily schedule for the first release.

**Files.** Update `render.yaml`, `Dockerfile` as needed, `app/example.env`, and `README.md`. Add web build configuration and an example environment file under `web/`.

**Verify before public signup.**

1. Build the web application and worker from a clean checkout. Run the TypeScript, Python, and PostgreSQL integration tests.
2. Deploy to staging and subscribe two controlled inboxes through the public website. Confirm both and choose different interests and limits.
3. Observe a scheduled run with eligible stories. Check its revision, exit status, per-reader delivery records, and the messages received in both inboxes. Confirm subjects, ordering, links, and story counts.
4. Change one reader’s preferences and unsubscribe the other. Observe the next eligible run and verify the updated selection and the excluded recipient.
5. Exercise a same-day retry in staging. Confirm previously successful deliveries are skipped. Once those checks pass, enable the production schedule and verify the first scheduled run with controlled recipients before sharing the signup link.
