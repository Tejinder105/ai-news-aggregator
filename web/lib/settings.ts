export function publicOrigin(): URL {
  const configured = process.env.PORTAL_ORIGIN;
  if (!configured && process.env.RENDER === "true") throw new Error("Set PORTAL_ORIGIN on Render");
  const url = new URL(configured || "http://localhost:3000");
  const loopback = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
  if (
    (url.protocol !== "https:" && !(loopback && url.protocol === "http:")) ||
    url.pathname !== "/" || url.username || url.password || url.search || url.hash
  ) {
    throw new Error("PORTAL_ORIGIN must be an HTTPS origin or an HTTP loopback origin");
  }
  return url;
}

export function permitsSubscriptionRequest(email: string): boolean {
  const mode = process.env.PORTAL_SIGNUP_MODE || "open";
  if (mode === "open") return true;
  if (mode !== "staging") return false;
  const allowed = new Set(
    (process.env.STAGING_SUBSCRIBER_EMAILS ?? "").split(",").map((value) => value.trim().toLowerCase()).filter(Boolean),
  );
  return allowed.size === 2 && allowed.has(email);
}
