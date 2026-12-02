import type { Metadata } from "next";
import Link from "next/link";
import { formTarget } from "../forms";
import { validToken } from "../../lib/subscriptions";

export const metadata: Metadata = { title: "Subscription link", robots: { index: false, follow: false } };

const actions = {
  confirm: ["Confirm your subscription", "Confirm this email address to activate your subscription.", "Confirm subscription"],
  manage: ["Open your preferences", "Continue to view or edit your subscription.", "Open preferences"],
  unsubscribe: ["Unsubscribe from the digest", "Confirm that you’d like to stop receiving the daily email.", "Unsubscribe"],
} as const;

export default async function EmailLink({ searchParams }: {
  searchParams: Promise<{ token?: string | string[]; purpose?: string | string[] }>;
}) {
  const { token, purpose } = await searchParams;
  if (!validToken(token) || (purpose !== "confirm" && purpose !== "manage" && purpose !== "unsubscribe")) {
    return (
      <main className="shell narrow">
        <h1>This link is incomplete</h1>
        <p className="muted mt-3">Open the full link from your email or <Link href="/manage" className="text-link">request a fresh link</Link>.</p>
      </main>
    );
  }
  const [title, description, label] = actions[purpose];
  return (
    <main className="shell narrow">
      <h1>{title}</h1>
      <p className="muted mt-3">{description}</p>
      <form method="post" action={formTarget} className="mt-7">
        <input type="hidden" name="action" value="redeem" />
        <input type="hidden" name="purpose" value={purpose} />
        <input type="hidden" name="token" value={token} />
        <button className="button" type="submit">{label}</button>
      </form>
    </main>
  );
}
