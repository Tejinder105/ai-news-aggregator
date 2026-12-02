import { defaultStoryCount, storyCounts, topicLabels, topics } from "../lib/contract";

export const formTarget = "/api/subscription";

export function EmailField() {
  return (
    <label className="grid gap-2 font-semibold">
      Email address
      <input className="input" type="email" name="email" autoComplete="email" maxLength={254} required />
    </label>
  );
}

export function PreferenceFields({ selected = [], storyCount = defaultStoryCount }: {
  selected?: string[];
  storyCount?: number;
}) {
  return (
    <>
      <fieldset aria-describedby="topics-help">
        <legend className="font-semibold">Topics you follow</legend>
        <p id="topics-help" className="muted text-sm">Choose any topics or leave this blank for a general digest.</p>
        <div className="mt-3 grid gap-2 sm:grid-cols-2">
          {topics.map((topic) => (
            <label key={topic} className="choice">
              <input type="checkbox" name="topic" value={topic} defaultChecked={selected.includes(topic)} />
              {topicLabels[topic] ?? topic}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend className="font-semibold">Maximum stories per email</legend>
        <div className="mt-3 grid grid-cols-3 gap-2">
          {storyCounts.map((count) => (
            <label key={count} className="choice justify-center">
              <input type="radio" name="storyCount" value={count} defaultChecked={count === storyCount} />
              {count}
            </label>
          ))}
        </div>
      </fieldset>
    </>
  );
}

const notices: Record<string, { message: string; error?: true }> = {
  sent: { message: "Check your inbox. If a link is available for that address, it will arrive shortly." },
  confirmed: { message: "Your email is confirmed and your subscription is active." },
  saved: { message: "Your preferences were saved." },
  unsubscribed: { message: "You’re unsubscribed. You can sign up again whenever you like." },
  expired: { message: "This link or session has expired or already been used. Request a fresh link below.", error: true },
  invalid: { message: "Check the values and try again.", error: true },
  unavailable: { message: "We couldn’t complete your request. Please try again in a moment.", error: true },
};

export function Notice({ value }: { value: string | string[] | undefined }) {
  const notice = typeof value === "string" && Object.hasOwn(notices, value) ? notices[value] : undefined;
  if (!notice) return null;
  return <p className="notice" role={notice.error ? "alert" : "status"}>{notice.message}</p>;
}
