import assert from "node:assert/strict";
import { test } from "node:test";
import { sendSubscriptionLink, subscriptionMailFailure } from "../lib/mail";

test("sends links over Brevo HTTPS and records rejected API requests safely", async (t) => {
  const env = process.env;
  process.env = {
    ...env,
    MY_EMAIL: "digest@example.test",
    PORTAL_ORIGIN: "https://digest.example.test",
    BREVO_API_KEY: "test-api-key",
    SMTP_SECURITY: "invalid-for-smtp",
  };
  t.after(() => { process.env = env; });

  let status = 201;
  const request = t.mock.method(globalThis, "fetch", async (url: string, options: RequestInit) => {
    assert.equal(url, "https://api.brevo.com/v3/smtp/email");
    assert.equal(options.method, "POST");
    assert.equal(new Headers(options.headers).get("api-key"), "test-api-key");
    assert.equal(options.redirect, "error");
    const body = JSON.parse(String(options.body));
    assert.deepEqual(body.sender, { name: "AI News Digest", email: "digest@example.test" });
    assert.deepEqual(body.to, [{ email: "reader@example.test" }]);
    assert.match(body.textContent, /https:\/\/digest\.example\.test\/email-link\?purpose=confirm&token=test-token/);
    return new Response("private provider response", { status });
  });

  await sendSubscriptionLink("reader@example.test", "confirm", "test-token");
  status = 403;
  await assert.rejects(sendSubscriptionLink("reader@example.test", "confirm", "test-token"), error => {
    assert.deepEqual(subscriptionMailFailure(error), { code: "BREVO_HTTP_ERROR", httpStatus: 403 });
    return true;
  });
  assert.equal(request.mock.callCount(), 2);
});
