import unittest
from unittest.mock import patch

from app.cron import main


class ScheduledDeliveryTest(unittest.TestCase):
    def run_with(self, mode, addresses=""):
        settings = {"DIGEST_DELIVERY_MODE": mode, "STAGING_SUBSCRIBER_EMAILS": addresses}
        with (
            patch("app.cron.get_nonempty_setting", side_effect=lambda key: settings[key]),
            patch("app.settings.get_nonempty_setting", side_effect=lambda key: settings[key]),
            patch("app.daily_runner.run_daily_pipeline", return_value={"success": True}) as run,
        ):
            if mode == "staging" and addresses in ("", "only@example.test,ONLY@example.test"):
                with self.assertRaisesRegex(ValueError, "two distinct controlled inboxes"):
                    main()
            else:
                self.assertEqual(main(), 0)
            return run

    def test_blueprint_default_and_invalid_staging_config_skip_pipeline(self):
        self.run_with("disabled").assert_not_called()
        self.run_with("staging").assert_not_called()
        self.run_with("staging", "only@example.test,ONLY@example.test").assert_not_called()

    def test_staging_forwards_only_the_two_normalized_inboxes(self):
        run = self.run_with("staging", " First@example.test,second@example.test ")
        run.assert_called_once_with(
            subscribers=True, allowed_recipients=frozenset({"first@example.test", "second@example.test"}),
        )

    def test_legacy_and_public_modes_remain_explicit(self):
        self.run_with("").assert_called_once_with(subscribers=False, allowed_recipients=None)
        self.run_with("subscribers").assert_called_once_with(subscribers=True, allowed_recipients=None)
