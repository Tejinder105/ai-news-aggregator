"use client";

export default function ErrorPage({ reset }: { reset: () => void }) {
  return (
    <main className="shell narrow">
      <h1>Something went wrong</h1>
      <p className="muted mt-3">Your request couldn’t be completed. Please try again.</p>
      <button className="button mt-7" onClick={reset}>Try again</button>
    </main>
  );
}
