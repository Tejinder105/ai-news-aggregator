import type { Metadata } from "next";
import { EmailField, formTarget, Notice } from "../forms";

export const metadata: Metadata = { title: "Manage subscription" };

export default async function Manage({ searchParams }: { searchParams: Promise<{ notice?: string | string[] }> }) {
  const { notice } = await searchParams;
  return (
    <main className="shell narrow">
      <h1>Manage your subscription</h1>
      <p className="muted mt-3">Enter your email address to get a secure link to edit your preferences or unsubscribe.</p>
      <Notice value={notice} />
      <form method="post" action={formTarget} className="mt-7 grid gap-5">
        <input type="hidden" name="action" value="request-management" />
        <EmailField />
        <button className="button justify-self-start" type="submit">Email me a link</button>
      </form>
    </main>
  );
}
