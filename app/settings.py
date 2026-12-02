import os
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import dotenv_values, load_dotenv

APP_DIR = Path(__file__).resolve().parent
ENV_FILES = (APP_DIR.parent / ".env.local", APP_DIR.parent / ".env", APP_DIR / ".env")


def load_settings() -> None:
    for path in ENV_FILES:
        if path.is_file():
            load_dotenv(path)


def get_nonempty_setting(name: str) -> str:
    value = os.getenv(name, "").strip()
    if value:
        return value
    for path in ENV_FILES:
        if path.is_file():
            value = (dotenv_values(path).get(name) or "").strip()
            if value:
                return value
    return ""


def portal_origin() -> str:
    value = get_nonempty_setting("PORTAL_ORIGIN")
    url = urlsplit(value)
    loopback = url.hostname in {"localhost", "127.0.0.1", "::1"}
    if (
        not url.hostname or url.username is not None or url.password is not None
        or url.query or url.fragment or url.path not in {"", "/"}
        or (url.scheme != "https" and not (loopback and url.scheme == "http"))
        or any(character.isspace() for character in value)
    ):
        raise ValueError("Set PORTAL_ORIGIN to the portal's HTTPS origin or an HTTP loopback origin")
    if url.port == 0:
        raise ValueError("Set a valid PORTAL_ORIGIN port")
    return f"{url.scheme}://{url.netloc}"


def staging_subscriber_emails() -> frozenset[str]:
    from app.subscriptions import normalize_email

    raw = get_nonempty_setting("STAGING_SUBSCRIBER_EMAILS")
    emails = frozenset(normalize_email(email) for email in raw.split(",") if email.strip())
    if len(emails) != 2:
        raise ValueError("Set STAGING_SUBSCRIBER_EMAILS to two distinct controlled inboxes")
    return emails
