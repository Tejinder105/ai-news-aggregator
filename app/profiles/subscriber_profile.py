from collections.abc import Iterable

TOPIC_LABELS = {
    "ai-research": "AI research",
    "coding-tools": "Coding tools",
    "model-releases": "Model releases",
    "agents": "AI agents",
    "industry-news": "Industry news",
}


def subscriber_profile(topics: Iterable[str]) -> dict:
    interests = [TOPIC_LABELS[topic] for topic in topics]
    return {
        "name": "there",
        "background": "Reader of a daily AI news digest",
        "expertise_level": "Unspecified",
        "interests": interests or ["General AI news across topics"],
        "preferences": {"prioritize_selected_topics": bool(interests)},
    }
