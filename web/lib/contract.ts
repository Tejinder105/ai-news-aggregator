import contract from "../../app/subscription_contract.json";

export const { topics, story_counts: storyCounts, default_story_count: defaultStoryCount } = contract;
export const topicLabels: Record<string, string> = {
  "ai-research": "AI research",
  "coding-tools": "Coding tools",
  "model-releases": "Model releases",
  agents: "AI agents",
  "industry-news": "Industry news",
};

export type Preferences = { topics: string[]; storyCount: number };

export function readPreferences(form: FormData): Preferences | null {
  const selected = form.getAll("topic");
  const count = form.get("storyCount");
  if (
    typeof count !== "string" || !storyCounts.some((value) => String(value) === count) ||
    !selected.every((topic): topic is string => typeof topic === "string" && topics.includes(topic))
  ) return null;

  return { topics: [...new Set(selected)], storyCount: Number(count) };
}

export function readEmail(form: FormData): string | null {
  const input = form.get("email");
  if (typeof input !== "string") return null;
  const email = input.trim().toLowerCase();
  const match = /^([a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*)@([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+)$/.exec(email);
  return email.length <= 254 && match && match[1].length <= 64 ? email : null;
}
