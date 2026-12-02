import logging

from app.settings import get_nonempty_setting, staging_subscriber_emails

logger = logging.getLogger(__name__)


def main() -> int:
    mode = get_nonempty_setting("DIGEST_DELIVERY_MODE") or "single"
    if mode == "disabled":
        logger.info("Scheduled digest delivery is disabled")
        return 0
    if mode not in {"single", "staging", "subscribers"}:
        raise ValueError("DIGEST_DELIVERY_MODE must be disabled, single, staging, or subscribers")
    recipients = staging_subscriber_emails() if mode == "staging" else None

    from app.daily_runner import run_daily_pipeline

    return int(not run_daily_pipeline(subscribers=mode != "single", allowed_recipients=recipients)["success"])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
