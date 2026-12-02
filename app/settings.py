import os
from pathlib import Path

from dotenv import dotenv_values, load_dotenv

APP_DIR = Path(__file__).resolve().parent
ENV_FILES = (APP_DIR.parent / ".env", APP_DIR / ".env")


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
