import json
from datetime import date, datetime, timezone
from pathlib import Path

_contract = json.loads(Path(__file__).with_name("subscription_contract.json").read_text(encoding="utf-8"))
TOPICS: tuple[str, ...] = tuple(_contract["topics"])
STORY_COUNTS: tuple[int, ...] = tuple(_contract["story_counts"])
DEFAULT_STORY_COUNT: int = _contract["default_story_count"]
DIGEST_DATE_TIMEZONE = {"UTC": timezone.utc}[_contract["digest_date_timezone"]]


def normalize_email(email: str) -> str:
    value = email.strip().lower()
    local, separator, domain = value.partition("@")
    if (
        not value.isascii() or len(value) > 254 or not separator or not local or not domain
        or "@" in domain or not all(32 < ord(character) < 127 for character in value)
    ):
        raise ValueError("Enter a valid email address")
    return value


def digest_date_for(run_started_at: datetime) -> date:
    if run_started_at.utcoffset() is None:
        raise ValueError("Digest run timestamp must include a timezone")
    return run_started_at.astimezone(DIGEST_DATE_TIMEZONE).date()
