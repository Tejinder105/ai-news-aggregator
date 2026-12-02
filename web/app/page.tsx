import { EmailField, formTarget, Notice, PreferenceFields } from "./forms";

export default async function Home({ searchParams }: { searchParams: Promise<{ notice?: string | string[] }> }) {
  const { notice } = await searchParams;
  return (
    <main className="shell signup-layout">
      <div className="signup-intro">
        <h1>AI news, in one daily read.</h1>
        <p className="muted mt-6">Follow the research, releases, and tools you care about in one email a day.</p>
      </div>
      <section className="panel" aria-labelledby="signup-title">
        <h2 id="signup-title">Subscribe to the digest</h2>
        <Notice value={notice} />
        <form method="post" action={formTarget} className="mt-5 grid gap-5">
          <input type="hidden" name="action" value="signup" />
          <EmailField />
          <PreferenceFields />
          <div>
            <button className="button w-full" type="submit">Send confirmation link</button>
            <p className="muted mt-3 text-sm">Change your preferences or unsubscribe at any time.</p>
          </div>
        </form>
      </section>
    </main>
  );
}
