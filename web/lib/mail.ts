import nodemailer from "nodemailer";
import { publicOrigin } from "./settings";
import type { LinkPurpose } from "./subscriptions";

const messages = {
  confirm: ["Confirm your AI News Digest subscription", "Confirm your email to start your subscription."],
  manage: ["Manage your AI News Digest subscription", "Open this link to update your topics or unsubscribe."],
  unsubscribe: ["Unsubscribe from AI News Digest", "Open this link to confirm that you want to stop receiving the digest."],
} satisfies Record<LinkPurpose, string[]>;

class SmtpConfigurationError extends Error {}

export function subscriptionMailFailure(error: unknown) {
  if (error instanceof SmtpConfigurationError) return { code: "CONFIGURATION", reason: error.message };

  const smtp = error as { code?: unknown; responseCode?: unknown } | null;
  return {
    code: typeof smtp?.code === "string" && /^[A-Z][A-Z0-9_]{1,31}$/.test(smtp.code) ? smtp.code : "UNKNOWN",
    responseCode: typeof smtp?.responseCode === "number" && Number.isInteger(smtp.responseCode) &&
      smtp.responseCode >= 400 && smtp.responseCode <= 599 ? smtp.responseCode : undefined,
  };
}

export async function sendSubscriptionLink(email: string, purpose: LinkPurpose, token: string) {
  const host = process.env.SMTP_HOST || "smtp.gmail.com";
  const security = process.env.SMTP_SECURITY || "ssl";
  const ports = { ssl: 465, starttls: 587, none: 1025 };
  if (security !== "ssl" && security !== "starttls" && security !== "none") throw new SmtpConfigurationError("Invalid SMTP_SECURITY");

  const sender = process.env.MY_EMAIL?.trim();
  const pass = process.env.APP_PASSWORD;
  const user = process.env.SMTP_USERNAME?.trim() || (pass ? sender : undefined);
  if (!sender || Boolean(user) !== Boolean(pass)) throw new SmtpConfigurationError("Configure SMTP sender and credentials");
  const port = Number(process.env.SMTP_PORT || ports[security]);
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new SmtpConfigurationError("Invalid SMTP_PORT");
  if (security === "none" && (user || !["localhost", "127.0.0.1", "::1"].includes(host))) {
    throw new SmtpConfigurationError("Plain SMTP is only supported for an unauthenticated local test inbox");
  }

  const transport = nodemailer.createTransport({
    host, port, secure: security === "ssl", requireTLS: security === "starttls",
    ignoreTLS: security === "none", auth: user && pass ? { user, pass } : undefined,
    connectionTimeout: 8_000, greetingTimeout: 8_000, socketTimeout: 12_000,
  });
  const url = new URL("/email-link", publicOrigin());
  url.searchParams.set("purpose", purpose);
  url.searchParams.set("token", token);
  const [subject, instruction] = messages[purpose];
  await transport.sendMail({
    from: { name: "AI News Digest", address: sender },
    to: { name: "", address: email },
    subject,
    text: `${instruction}\n\n${url}\n\nIf you didn’t request this email, you can ignore it.`,
  });
}
