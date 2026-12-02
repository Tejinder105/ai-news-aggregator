import assert from "node:assert/strict";
import { test } from "node:test";
import { readEmail, readPreferences, topicLabels, topics } from "../lib/contract";
import { permitsSubscriptionRequest } from "../lib/settings";

test("normalizes one address and rejects invalid inputs", () => {
  const form = new FormData();
  form.set("email", " Reader+News@Example.com ");
  assert.equal(readEmail(form), "reader+news@example.com");
  for (const input of ["reader@example.com,other@example.com", "reader@-example.com", "x\ny@example.com"]) {
    form.set("email", input);
    assert.equal(readEmail(form), null);
  }
});

test("validates preferences against the Python contract", () => {
  assert.ok(topics.every((topic) => topicLabels[topic]));
  const form = new FormData();
  form.set("storyCount", "10");
  form.append("topic", "agents");
  form.append("topic", "agents");
  assert.deepEqual(readPreferences(form), { storyCount: 10, topics: ["agents"] });
  form.append("topic", "unknown");
  assert.equal(readPreferences(form), null);
  form.delete("topic");
  form.set("storyCount", "11");
  assert.equal(readPreferences(form), null);
});

test("staging allows requests only for the two controlled addresses", (t) => {
  const saved = { mode: process.env.PORTAL_SIGNUP_MODE, addresses: process.env.STAGING_SUBSCRIBER_EMAILS };
  t.after(() => {
    if (saved.mode === undefined) delete process.env.PORTAL_SIGNUP_MODE;
    else process.env.PORTAL_SIGNUP_MODE = saved.mode;
    if (saved.addresses === undefined) delete process.env.STAGING_SUBSCRIBER_EMAILS;
    else process.env.STAGING_SUBSCRIBER_EMAILS = saved.addresses;
  });
  process.env.PORTAL_SIGNUP_MODE = "staging";
  process.env.STAGING_SUBSCRIBER_EMAILS = " First@example.test, second@example.test ";
  assert.ok(permitsSubscriptionRequest("first@example.test"));
  assert.ok(!permitsSubscriptionRequest("other@example.test"));
  process.env.STAGING_SUBSCRIBER_EMAILS = "first@example.test";
  assert.ok(!permitsSubscriptionRequest("first@example.test"));
  process.env.PORTAL_SIGNUP_MODE = "open";
  assert.ok(permitsSubscriptionRequest("other@example.test"));
});
