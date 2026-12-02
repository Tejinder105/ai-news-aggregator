import assert from "node:assert/strict";
import { execFile, spawn } from "node:child_process";
import { createHash, randomBytes, randomUUID } from "node:crypto";
import { createServer, type Server, type Socket } from "node:net";
import { join, resolve } from "node:path";
import { test } from "node:test";
import { setTimeout as delay } from "node:timers/promises";
import { promisify } from "node:util";
import { Pool } from "pg";

async function listen(server: Server): Promise<number> {
  await new Promise<void>((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  const address = server.address();
  assert(address && typeof address === "object");
  return address.port;
}

function fakeSmtp() {
  const mail: string[] = [];
  const sockets = new Set<Socket>();
  let failNext = false;
  let failures = 0;
  const server = createServer((socket) => {
    sockets.add(socket);
    socket.on("close", () => sockets.delete(socket));
    socket.setEncoding("utf8");
    socket.write("220 local test SMTP\r\n");
    let buffer = "";
    let data: string[] | null = null;
    socket.on("error", () => socket.destroy());
    socket.on("data", (part) => {
      buffer += part;
      let boundary: number;
      while ((boundary = buffer.indexOf("\r\n")) >= 0) {
        const line = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        if (data) {
          if (line !== ".") {
            data.push(line);
            continue;
          }
          mail.push(data.join("\r\n"));
          data = null;
          socket.write("250 accepted\r\n");
        } else if (line.toUpperCase() === "DATA") {
          if (failNext) {
            failNext = false;
            failures += 1;
            socket.write("554 test rejection\r\n");
          } else {
            data = [];
            socket.write("354 send data\r\n");
          }
        } else if (line.toUpperCase() === "QUIT") {
          socket.end("221 goodbye\r\n");
        } else {
          socket.write("250 OK\r\n");
        }
      }
    });
  });
  return {
    server, mail, rejectNext: () => { failNext = true; }, failures: () => failures,
    close: () => {
      for (const socket of sockets) socket.destroy();
      server.close();
    },
  };
}

async function waitFor(check: () => boolean | Promise<boolean>, label: string) {
  for (let attempt = 0; attempt < 100; attempt += 1) {
    if (await check()) return;
    await delay(100);
  }
  assert.fail(label);
}

const connectionString = process.env.TEST_POSTGRES_URL;
const testPython = process.env.TEST_PYTHON;
const runFile = promisify(execFile);

test("reader workflow over HTTP, PostgreSQL, and local SMTP", { skip: !connectionString, timeout: 180_000 }, async (t) => {
  const db = new Pool({ connectionString, connectionTimeoutMillis: 5_000, query_timeout: 5_000 });
  const tag = randomUUID().slice(0, 12);
  const first = `reader-${tag}@example.test`;
  const second = `other-${tag}@example.test`;
  const failed = `failed-${tag}@example.test`;
  let inboxOffset = 0;
  t.after(async () => {
    try {
      await db.query("DELETE FROM subscribers WHERE email = ANY($1)", [[first, second, failed]]);
    } finally {
      await db.end();
    }
  });

  const smtp = fakeSmtp();
  const smtpPort = await listen(smtp.server);
  t.after(() => smtp.close());
  const portProbe = createServer();
  const port = await listen(portProbe);
  await new Promise<void>((resolve) => portProbe.close(() => resolve()));
  const origin = `http://127.0.0.1:${port}`;
  const next = spawn(process.execPath, [join("node_modules", "next", "dist", "bin", "next"),
    "start", "--hostname", "127.0.0.1", "--port", String(port)], {
    env: {
      ...process.env, PORTAL_ORIGIN: origin, PORTAL_SIGNUP_MODE: "open", DATABASE_URL: connectionString,
      SMTP_HOST: "127.0.0.1", SMTP_PORT: String(smtpPort), SMTP_SECURITY: "none",
      MY_EMAIL: "digest@example.test", SMTP_USERNAME: "", APP_PASSWORD: "", BREVO_API_KEY: "",
    },
    stdio: ["ignore", "ignore", "ignore"],
  });
  t.after(() => next.kill());

  function post(values: Record<string, string>, cookie = "", requestOrigin = origin) {
    return fetch(origin + "/api/subscription", {
      method: "POST", redirect: "manual",
      headers: { origin: requestOrigin, ...(cookie ? { cookie } : {}) },
      body: new URLSearchParams(values),
    });
  }
  function linkFrom(message: string, purpose?: "manage" | "unsubscribe"): URL {
    const decoded = message.replace(/=\r\n/g, "").replace(/=3D/g, "=");
    const url = decoded.match(/http:\/\/\S+\/email-link\?[^\s<]+/g)?.find(
      (value) => !purpose || new URL(value).searchParams.get("purpose") === purpose,
    );
    assert(url, "Expected an email link");
    return new URL(url);
  }
  async function sentLink(index: number): Promise<URL> {
    index += inboxOffset;
    await waitFor(() => smtp.mail.length > index, "Expected a subscription email");
    return linkFrom(smtp.mail[index]);
  }
  function redeem(url: URL) {
    return post({
      action: "redeem", token: url.searchParams.get("token")!, purpose: url.searchParams.get("purpose")!,
    });
  }
  async function status(email: string) {
    return (await db.query("SELECT status FROM subscribers WHERE email = $1", [email])).rows[0]?.status;
  }
  function signup(email: string, topic = "agents", storyCount = "5") {
    return post({ action: "signup", email, topic, storyCount });
  }

  async function scheduledRun(day: number) {
    assert(testPython);
    const cwd = resolve("..");
    const { stderr } = await runFile(testPython, ["-B", "tests/staging_worker_fixture.py"], {
      cwd,
      env: {
        ...process.env, PYTHONPATH: cwd, DATABASE_URL: connectionString, PORTAL_ORIGIN: origin,
        SMTP_HOST: "127.0.0.1", SMTP_PORT: String(smtpPort), SMTP_SECURITY: "none",
        MY_EMAIL: "digest@example.test", SMTP_USERNAME: "", APP_PASSWORD: "",
        DIGEST_DELIVERY_MODE: "staging", STAGING_SUBSCRIBER_EMAILS: first + "," + second,
        STAGING_TEST_DAY: String(day), STAGING_TEST_TAG: tag,
      },
    });
    return stderr;
  }

  await waitFor(async () => {
    try { return (await fetch(origin)).ok; } catch { return false; }
  }, "Next.js production server did not start");
  assert.equal(await (await fetch(origin + "/api/health")).text(), "ok");
  assert.equal((await post({ action: "signup" }, "", "https://other.example")).status, 403);
  assert.equal((await signup(first)).headers.get("location"), origin + "/?notice=sent");
  const confirm = await sentLink(0);
  const preview = await fetch(confirm);
  assert.match(await preview.text(), /Confirm your subscription/);
  assert.equal(preview.headers.get("referrer-policy"), "strict-origin");
  assert.equal(await status(first), "pending");
  assert.equal((await redeem(confirm)).headers.get("location"), origin + "/?notice=confirmed");
  assert.equal((await redeem(confirm)).headers.get("location"), origin + "/manage?notice=expired");
  assert.equal(await status(first), "active");

  assert.equal((await signup(first, "coding-tools", "15")).headers.get("location"), origin + "/?notice=sent");
  const manage = await sentLink(1);
  assert.equal(manage.searchParams.get("purpose"), "manage");
  const access = await redeem(manage);
  const setCookie = access.headers.get("set-cookie") ?? "";
  assert.match(setCookie, /HttpOnly/i);
  assert.match(setCookie, /SameSite=lax/i);
  const cookie = setCookie.split(";")[0];
  const page = await (await fetch(origin + "/preferences", { headers: { cookie } })).text();
  assert.ok(page.includes(first));
  assert.match(page, /<input(?=[^>]*name="topic")(?=[^>]*checked="")(?=[^>]*value="agents")[^>]*>/);
  assert.equal((await redeem(manage)).headers.get("location"), origin + "/manage?notice=expired");

  await signup(second, "ai-research", "10");
  await redeem(await sentLink(2));
  assert.equal(await status(second), "active");
  let directUnsubscribe: URL | undefined;
  let directManagement: URL | undefined;
  if (testPython) {
    const log = await scheduledRun(0);
    assert.match(log, /'sent': 2/);
    assert.equal(smtp.mail.length, 5);
    const [firstDigest, secondDigest] = smtp.mail.slice(3);
    assert.ok(firstDigest.includes(first) && !firstDigest.includes(second));
    assert.ok(secondDigest.includes(second) && !secondDigest.includes(first));
    assert.match(firstDigest, /1\. AI agents story/);
    assert.match(secondDigest, /1\. AI research story/);
    assert.match(firstDigest, /5\. .*story/);
    assert.doesNotMatch(firstDigest, /6\. .*story/);
    assert.match(secondDigest, /6\. .*story/);
    assert.match(firstDigest, /Unsubscribe/);
    assert.match(secondDigest, /Manage preferences/);
    directUnsubscribe = linkFrom(firstDigest, "unsubscribe");
    directManagement = linkFrom(secondDigest, "manage");
    assert.match(await scheduledRun(0), /'already_sent': 2/);
    assert.equal(smtp.mail.length, 5);
    inboxOffset += 2;
  }
  const saved = await post({ action: "save", topic: "coding-tools", storyCount: "15", email: second }, cookie);
  assert.equal(saved.headers.get("location"), origin + "/preferences?notice=saved");
  const { rows: preferences } = await db.query(
    `SELECT s.email, s.story_count, t.topic FROM subscribers s JOIN subscriber_topics t ON t.subscriber_id = s.id
     WHERE s.email = ANY($1) ORDER BY s.email`, [[first, second]],
  );
  assert.deepEqual(preferences, [
    { email: second, story_count: 10, topic: "ai-research" },
    { email: first, story_count: 15, topic: "coding-tools" },
  ]);

  await post({ action: "request-management", email: first });
  const expiring = await sentLink(3);
  const hash = createHash("sha256").update(expiring.searchParams.get("token")!).digest("hex");
  await db.query(
    "UPDATE subscription_tokens SET created_at = now() - interval '2 hours', expires_at = now() - interval '1 hour' WHERE token_hash = $1",
    [hash],
  );
  assert.equal((await redeem(expiring)).headers.get("location"), origin + "/manage?notice=expired");
  const limited = await post({ action: "request-management", email: first });
  assert.equal(limited.headers.get("location"), origin + "/manage?notice=sent");
  const { rows: [limit] } = await db.query(
    "SELECT request_count FROM subscription_request_limits WHERE scope = $1",
    ["email:" + createHash("sha256").update(first).digest("hex")],
  );
  assert.equal(limit.request_count, 3);

  const unsubscription = await fetch(directUnsubscribe ?? origin + "/preferences/unsubscribe", { headers: { cookie } });
  assert.match(await unsubscription.text(), /Unsubscribe from the digest/);
  assert.equal(await status(first), "active");
  const unsubscribeResponse = directUnsubscribe ? await redeem(directUnsubscribe) : await post({ action: "unsubscribe" }, cookie);
  assert.equal(unsubscribeResponse.headers.get("location"), origin + "/manage?notice=unsubscribed");
  assert.equal(await status(first), "unsubscribed");
  assert.equal((await post({ action: "save", storyCount: "5" }, cookie)).headers.get("location"), origin + "/manage?notice=expired");
  assert.equal(await status(second), "active");

  if (directManagement) {
    const secondAccess = await redeem(directManagement);
    const secondCookie = (secondAccess.headers.get("set-cookie") ?? "").split(";")[0];
    assert.equal(
      (await post({ action: "save", topic: "agents", storyCount: "5" }, secondCookie)).headers.get("location"),
      origin + "/preferences?notice=saved",
    );
    const log = await scheduledRun(1);
    assert.match(log, /'sent': 1/);
    const latest = smtp.mail.at(-1)!;
    assert.ok(latest.includes(second) && !latest.includes(first));
    assert.match(latest, /1\. AI agents story/);
    assert.doesNotMatch(latest, /6\. .*story/);
    inboxOffset += 1;
  }

  smtp.rejectNext();
  assert.equal((await signup(failed)).headers.get("location"), origin + "/?notice=sent");
  await waitFor(() => smtp.failures() === 1, "Expected SMTP rejection");
  assert.equal(await status(failed), "pending");

  await db.query("DELETE FROM subscription_request_limits WHERE scope = $1", [
    "email:" + createHash("sha256").update(first).digest("hex"),
  ]);
  assert.equal((await signup(first, "model-releases")).headers.get("location"), origin + "/?notice=sent");
  assert.equal(await status(first), "unsubscribed");
  assert.equal((await redeem(await sentLink(4))).headers.get("location"), origin + "/?notice=confirmed");
  assert.equal(await status(first), "active");

  const cancel = new URL("/email-link", origin);
  const cancelToken = randomBytes(32).toString("base64url");
  cancel.searchParams.set("purpose", "unsubscribe");
  cancel.searchParams.set("token", cancelToken);
  await db.query(
    `INSERT INTO subscription_tokens (token_hash, subscriber_id, purpose, expires_at)
     SELECT $1, id, 'unsubscribe', now() + interval '1 hour' FROM subscribers WHERE email = $2`,
    [createHash("sha256").update(cancelToken).digest("hex"), first],
  );
  assert.match(await (await fetch(cancel)).text(), /Unsubscribe from the digest/);
  assert.equal(await status(first), "active");
  const concurrent = await Promise.all([redeem(cancel), redeem(cancel)]);
  assert.deepEqual(concurrent.map((response) => response.headers.get("location")).sort(), [
    origin + "/manage?notice=expired", origin + "/manage?notice=unsubscribed",
  ]);
  assert.equal(await status(first), "unsubscribed");
});
