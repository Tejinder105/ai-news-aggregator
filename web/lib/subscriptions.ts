import { createHash, randomBytes } from "node:crypto";
import type { PoolClient } from "pg";
import type { Preferences } from "./contract";
import { database, transaction } from "./db";

export type LinkPurpose = "confirm" | "manage" | "unsubscribe";
type Status = "pending" | "active" | "unsubscribed";
type Subscriber = { id: number; email: string; status: Status; story_count: number };
type SignupDraft = Preferences | null;
const sessionMinutes = 30;
const rateLimited = Symbol("rate limited");
export const sessionMaxAge = sessionMinutes * 60;
export const sessionCookie = "digest_preferences";

export function validToken(token: unknown): token is string {
  return typeof token === "string" && /^[A-Za-z0-9_-]{43}$/.test(token);
}

function hash(value: string): string {
  return createHash("sha256").update(value).digest("hex");
}

async function issueToken(
  client: PoolClient, id: number, purpose: LinkPurpose | "session", minutes: number, draft: SignupDraft = null,
): Promise<string> {
  const token = randomBytes(32).toString("base64url");
  await client.query(
    `INSERT INTO subscription_tokens (token_hash, subscriber_id, purpose, expires_at, signup_preferences)
     VALUES ($1, $2, $3, CURRENT_TIMESTAMP + $4::int * interval '1 minute', $5)`,
    [hash(token), id, purpose, minutes, draft === null ? null : JSON.stringify(draft)],
  );
  return token;
}

async function allowRequest(client: PoolClient, scope: string, limit: number): Promise<boolean> {
  const result = await client.query(
    `INSERT INTO subscription_request_limits AS limits (scope, request_count)
     VALUES ($1, 1)
     ON CONFLICT (scope) DO UPDATE SET
       request_count = CASE WHEN limits.window_started_at <= CURRENT_TIMESTAMP - interval '1 hour'
                            THEN 1 ELSE limits.request_count + 1 END,
       window_started_at = CASE WHEN limits.window_started_at <= CURRENT_TIMESTAMP - interval '1 hour'
                                THEN CURRENT_TIMESTAMP ELSE limits.window_started_at END
     WHERE limits.window_started_at <= CURRENT_TIMESTAMP - interval '1 hour' OR limits.request_count < $2
     RETURNING scope`,
    [scope, limit],
  );
  return result.rowCount === 1;
}

export async function requestLink(email: string, draft: SignupDraft): Promise<{ purpose: LinkPurpose; token: string } | null> {
  try {
    return await transaction(async (client) => {
      if (!(await allowRequest(client, "global", 60))) return null;
      if (!(await allowRequest(client, "email:" + hash(email), 3))) throw rateLimited;

      await client.query(
        `DELETE FROM subscription_request_limits WHERE scope IN (
           SELECT scope FROM subscription_request_limits
           WHERE window_started_at < CURRENT_TIMESTAMP - interval '1 day'
           ORDER BY window_started_at LIMIT 50 FOR UPDATE SKIP LOCKED
         )`,
      );
      if (draft !== null) {
        await client.query("INSERT INTO subscribers (email) VALUES ($1) ON CONFLICT (email) DO NOTHING", [email]);
      }
      const { rows: [subscriber] } = await client.query<Subscriber>(
        "SELECT id, status FROM subscribers WHERE email = $1 FOR UPDATE", [email],
      );
      if (!subscriber) return null;
      await client.query("DELETE FROM subscription_tokens WHERE subscriber_id = $1 AND expires_at <= clock_timestamp()", [subscriber.id]);
      if (draft !== null && subscriber.status !== "active") {
        return { purpose: "confirm", token: await issueToken(client, subscriber.id, "confirm", 60, draft) };
      }
      if (subscriber.status !== "active") return null;
      return { purpose: "manage", token: await issueToken(client, subscriber.id, "manage", 15) };
    });
  } catch (error) {
    if (error === rateLimited) return null;
    throw error;
  }
}

async function lockSubscriber(client: PoolClient, token: string, purpose: LinkPurpose | "session") {
  const { rows: [subscriber] } = await client.query<Subscriber>(
    `SELECT s.id, s.status FROM subscribers s
     JOIN subscription_tokens t ON s.id = t.subscriber_id
     WHERE t.token_hash = $1 AND t.purpose = $2
       AND t.expires_at > clock_timestamp() AND t.consumed_at IS NULL
     FOR UPDATE OF s`,
    [hash(token), purpose],
  );
  return subscriber;
}

async function replacePreferences(client: PoolClient, id: number, preferences: Preferences) {
  await client.query("UPDATE subscribers SET story_count = $1 WHERE id = $2", [preferences.storyCount, id]);
  await client.query("DELETE FROM subscriber_topics WHERE subscriber_id = $1", [id]);
  await client.query(
    "INSERT INTO subscriber_topics (subscriber_id, topic) SELECT $1, unnest($2::text[])",
    [id, preferences.topics],
  );
}

async function revokeTokens(client: PoolClient, id: number) {
  await client.query(
    `UPDATE subscription_tokens SET consumed_at = clock_timestamp(), signup_preferences = NULL
     WHERE subscriber_id = $1 AND consumed_at IS NULL`,
    [id],
  );
}

async function unsubscribe(client: PoolClient, id: number) {
  await client.query("UPDATE subscribers SET status = 'unsubscribed' WHERE id = $1", [id]);
  await revokeTokens(client, id);
}

export async function redeemLink(token: string, purpose: LinkPurpose): Promise<{ session?: string } | null> {
  if (!validToken(token)) return null;
  return transaction(async (client) => {
    const subscriber = await lockSubscriber(client, token, purpose);
    if (!subscriber || (purpose === "confirm" ? subscriber.status === "active" : subscriber.status !== "active")) {
      return null;
    }
    const { rows: [used] } = await client.query<{ signup_preferences: SignupDraft }>(
      `UPDATE subscription_tokens SET consumed_at = clock_timestamp()
       WHERE token_hash = $1 AND purpose = $2 AND consumed_at IS NULL AND expires_at > clock_timestamp()
       RETURNING signup_preferences`,
      [hash(token), purpose],
    );
    if (!used) return null;
    if (purpose === "confirm") {
      if (used.signup_preferences) await replacePreferences(client, subscriber.id, used.signup_preferences);
      await client.query("UPDATE subscription_tokens SET signup_preferences = NULL WHERE token_hash = $1", [hash(token)]);
      await client.query(
        "UPDATE subscribers SET status = 'active', confirmed_at = clock_timestamp() WHERE id = $1",
        [subscriber.id],
      );
      await revokeTokens(client, subscriber.id);
      return {};
    }
    if (purpose === "unsubscribe") {
      await unsubscribe(client, subscriber.id);
      return {};
    }
    return { session: await issueToken(client, subscriber.id, "session", sessionMinutes) };
  });
}

export async function readSubscription(token: string | undefined) {
  if (!validToken(token)) return null;
  const { rows: [result] } = await database().query<{
    email: string; storyCount: number; topics: string[];
  }>(
    `SELECT s.email, s.story_count AS "storyCount",
       ARRAY(SELECT topic FROM subscriber_topics WHERE subscriber_id = s.id ORDER BY topic) AS topics
     FROM subscribers s JOIN subscription_tokens t ON s.id = t.subscriber_id
     WHERE t.token_hash = $1 AND t.purpose = 'session' AND t.expires_at > clock_timestamp()
       AND t.consumed_at IS NULL AND s.status = 'active'`,
    [hash(token)],
  );
  return result ?? null;
}

export async function changeSubscription(token: string | undefined, preferences: Preferences | "unsubscribe" | "signout") {
  if (!validToken(token)) return false;
  return transaction(async (client) => {
    const subscriber = await lockSubscriber(client, token, "session");
    if (!subscriber || subscriber.status !== "active") return false;
    const { rowCount } = await client.query(
      `SELECT 1 FROM subscription_tokens
       WHERE token_hash = $1 AND purpose = 'session' AND consumed_at IS NULL AND expires_at > clock_timestamp()`,
      [hash(token)],
    );
    if (rowCount !== 1) return false;
    if (preferences === "unsubscribe") await unsubscribe(client, subscriber.id);
    else if (preferences === "signout") {
      await client.query("UPDATE subscription_tokens SET consumed_at = clock_timestamp() WHERE token_hash = $1", [hash(token)]);
    } else await replacePreferences(client, subscriber.id, preferences);
    return true;
  });
}
