import nodemailer from "nodemailer";
import { publicOrigin } from "./settings";
import type { LinkPurpose } from "./subscriptions";

const messages = {
  confirm: ["Confirm your AI News Digest subscription", "Confirm your email to start your subscription."],
  manage: ["Manage your AI News Digest subscription", "Open this link to update your topics or unsubscribe."],
  unsubscribe: ["Unsubscribe from AI News Digest", "Open this link to confirm that you want to stop receiving the digest."],
} satisfies Record<LinkPurpose, string[]>;

class MailConfigurationError extends Error {}

class BrevoMailError extends Error {
  constructor(readonly code: string, readonly httpStatus?: number) {
    super(code);
  }
}

export function subscriptionMailFailure(error: unknown) {
  if (error instanceof MailConfigurationError) return { code: "CONFIGURATION", reason: error.message };
  if (error instanceof BrevoMailError) return { code: error.code, httpStatus: error.httpStatus };

  const smtp = error as { code?: unknown; responseCode?: unknown } | null;
  return {
    code: typeof smtp?.code === "string" && /^[A-Z][A-Z0-9_]{1,31}$/.test(smtp.code) ? smtp.code : "UNKNOWN",
    responseCode: typeof smtp?.responseCode === "number" && Number.isInteger(smtp.responseCode) &&
      smtp.responseCode >= 400 && smtp.responseCode <= 599 ? smtp.responseCode : undefined,
  };
}

export async function sendSubscriptionLink(email: string, purpose: LinkPurpose, token: string) {
  const sender = process.env.MY_EMAIL?.trim();
  if (!sender) throw new MailConfigurationError("Set MY_EMAIL to the sender address");

  const url = new URL("/email-link", publicOrigin());
  url.searchParams.set("purpose", purpose);
  url.searchParams.set("token", token);
  const [subject, instruction] = messages[purpose];
  const text = `${instruction}\n\n${url}\n\nIf you didn’t request this email, you can ignore it.`;
  const name = "AI News Digest";
  const apiKey = process.env.BREVO_API_KEY?.trim();
  if (apiKey) {
    const signal = AbortSignal.timeout(10_000);
    let response: Response;
    try {
      response = await fetch("https://api.brevo.com/v3/smtp/email", {
        method: "POST",
        headers: { "api-key": apiKey, "Content-Type": "application/json" },
        body: JSON.stringify({ sender: { name, email: sender }, to: [{ email }], subject, textContent: text }),
        signal,
        redirect: "error",
      });
    } catch {
      throw new BrevoMailError(signal.aborted ? "BREVO_TIMEOUT" : "BREVO_CONNECTION");
    }
    await response.body?.cancel().catch(() => {});
    if (!response.ok) throw new BrevoMailError("BREVO_HTTP_ERROR", response.status);
    return;
  }

  const host = process.env.SMTP_HOST || "smtp.gmail.com";
  const security = process.env.SMTP_SECURITY || "ssl";
  const ports = { ssl: 465, starttls: 587, none: 1025 };
  if (security !== "ssl" && security !== "starttls" && security !== "none") throw new MailConfigurationError("Invalid SMTP_SECURITY");

  const pass = process.env.APP_PASSWORD;
  const user = process.env.SMTP_USERNAME?.trim() || (pass ? sender : undefined);
  if (Boolean(user) !== Boolean(pass)) throw new MailConfigurationError("Configure SMTP sender and credentials");
  const port = Number(process.env.SMTP_PORT || ports[security]);
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new MailConfigurationError("Invalid SMTP_PORT");
  if (security === "none" && (user || !["localhost", "127.0.0.1", "::1"].includes(host))) {
    throw new MailConfigurationError("Plain SMTP is only supported for an unauthenticated local test inbox");
  }

  const transport = nodemailer.createTransport({
    host, port, secure: security === "ssl", requireTLS: security === "starttls",
    ignoreTLS: security === "none", auth: user && pass ? { user, pass } : undefined,
    connectionTimeout: 8_000, greetingTimeout: 8_000, socketTimeout: 12_000,
  });
  await transport.sendMail({
    from: { name, address: sender },
    to: { name: "", address: email },
    subject,
    text,
  });
}
