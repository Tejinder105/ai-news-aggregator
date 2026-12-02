import { cookies } from "next/headers";
import Link from "next/link";
import { redirect } from "next/navigation";
import { readSubscription, sessionCookie } from "../../../lib/subscriptions";
import { formTarget } from "../../forms";

export default async function Unsubscribe() {
  const subscriber = await readSubscription((await cookies()).get(sessionCookie)?.value);
  if (!subscriber) redirect("/manage?notice=expired");
  return (
    <main className="shell narrow">
      <h1>Unsubscribe from the digest</h1>
      <p className="muted mt-3 wrap-anywhere">We’ll stop sending the daily digest to <strong>{subscriber.email}</strong>.</p>
      <div className="mt-7 flex flex-wrap items-center gap-5">
        <form method="post" action={formTarget}>
          <input type="hidden" name="action" value="unsubscribe" />
          <button className="button" type="submit">Unsubscribe</button>
        </form>
        <Link href="/preferences" className="text-link">Keep my subscription</Link>
      </div>
    </main>
  );
}
