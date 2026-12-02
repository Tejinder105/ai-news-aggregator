# Render staging runbook

The Render Blueprint provisions a paid Docker web service, a cron job, and a private PostgreSQL 17 instance in Singapore. Review the plan costs in the Render workspace before applying it. The existing SMTP setup uses port 465, which Render blocks on free web services. See [Render’s SMTP guidance](https://render.com/articles/can-i-send-email-over-smtp-from-render).

## Deploy the staging configuration

1. Push the reviewed changes to the GitHub branch connected to the Render Blueprint. Apply `render.yaml` in the intended Render workspace. Both services should use the same commit and the same database.
2. Set `PORTAL_ORIGIN` on both services to the exact HTTPS address of the portal, with no path. Configure `MY_EMAIL` and `APP_PASSWORD` privately on both services. Keep authenticated SMTP on SSL or STARTTLS and set `SMTP_USERNAME` if it differs from the sender address.
3. Set `OPENROUTER_API_KEY` on the cron job. Set `STAGING_SUBSCRIBER_EMAILS` to the same two controlled inboxes on both services, separated by a comma. The Blueprint starts with `PORTAL_SIGNUP_MODE=staging` and `DIGEST_DELIVERY_MODE=disabled`. The portal restricts confirmation and management emails to the two inboxes.
4. Deploy the web service. Its pre-deploy command applies the database migrations. Confirm `/api/health` returns HTTP 200 and verify the deployed commit. Confirm cron is running the same revision. Keep delivery disabled until both controlled inboxes have confirmed their subscriptions.

## Verify the workflow

1. Sign up through the deployed portal with both controlled addresses. Confirm both emails, choose different topics and story limits, and record those settings.
2. Set `DIGEST_DELIVERY_MODE=staging` on the cron job and deploy that environment change. The daily schedule is 09:00 India time (03:30 UTC). A manual run can help debug setup. A scheduled run with eligible stories is the acceptance check.
3. Check the run revision and exit status. Confirm a successful send for each subscriber in the job log and in the delivery records. Check both inboxes for recipient isolation, expected story counts and ordering, working original links, and working management and unsubscribe links.
4. Rerun on the same UTC date and check that both sends are skipped and neither inbox receives a duplicate.
5. Change one reader’s preferences and unsubscribe the other. On the following eligible scheduled run, verify the updated digest arrives only in the remaining inbox. An empty run verifies the skip path. Use a run with eligible stories to verify delivery.
6. Keep the allowlist in place until the release owner approves public signup. Open signup with `PORTAL_SIGNUP_MODE=open` and enable subscriber delivery with `DIGEST_DELIVERY_MODE=subscribers` when ready. Record rollout values in the Blueprint before the next sync so its safe defaults don’t overwrite the dashboard settings.

During an incident, set `DIGEST_DELIVERY_MODE=disabled` to stop scheduled sends, or suspend the cron job in Render. The database preserves delivery attempts for reconciliation. See the [delivery reconciliation notes](../README.md#send-subscriber-digests).
