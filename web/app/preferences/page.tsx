import type { Metadata } from "next";
import { cookies } from "next/headers";
import Link from "next/link";
import { redirect } from "next/navigation";
import { readSubscription, sessionCookie } from "../../lib/subscriptions";
import { formTarget, Notice, PreferenceFields } from "../forms";

export const metadata: Metadata = { title: "Digest preferences", robots: { index: false, follow: false } };

export default async function Preferences({ searchParams }: { searchParams: Promise<{ notice?: string | string[] }> }) {
  const [cookieStore, { notice }] = await Promise.all([cookies(), searchParams]);
  const subscriber = await readSubscription(cookieStore.get(sessionCookie)?.value);
  if (!subscriber) redirect("/manage?notice=expired");

  return (
    <main className="shell narrow">
      <h1>Your digest preferences</h1>
      <p className="muted mt-3 wrap-anywhere">Signed in as <strong>{subscriber.email}</strong>.</p>
      <Notice value={notice} />
      <form method="post" action={formTarget} className="mt-7 grid gap-6">
        <input type="hidden" name="action" value="save" />
        <PreferenceFields selected={subscriber.topics} storyCount={subscriber.storyCount} />
        <button className="button justify-self-start" type="submit">Save preferences</button>
      </form>
      <div className="settings-footer">
        <Link href="/preferences/unsubscribe" className="text-link">Unsubscribe</Link>
        <form method="post" action={formTarget}>
          <input type="hidden" name="action" value="signout" />
          <button className="text-link" type="submit">Sign out</button>
        </form>
      </div>
    </main>
  );
}
