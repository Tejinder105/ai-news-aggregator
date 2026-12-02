import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.agent.openrouter import create_client
from app.settings import load_settings


class SettingsTest(unittest.TestCase):
    def test_legacy_app_env_supplies_key_when_process_and_root_values_are_blank(self):
        with tempfile.TemporaryDirectory() as directory:
            root_env = Path(directory) / ".env"
            app_env = Path(directory) / "app.env"
            root_env.write_text("OPENROUTER_API_KEY=\nSMTP_PORT=465\n", encoding="utf-8")
            app_env.write_text("OPENROUTER_API_KEY=example-test-key\nSMTP_PORT=587\n", encoding="utf-8")
            with patch.dict(os.environ, {"OPENROUTER_API_KEY": ""}, clear=True), patch(
                "app.settings.ENV_FILES", (root_env, app_env)
            ), patch("app.agent.openrouter.OpenAI") as client:
                load_settings()
                create_client()
                self.assertEqual(os.environ["SMTP_PORT"], "465")
                client.assert_called_once_with(
                    api_key="example-test-key", base_url="https://openrouter.ai/api/v1"
                )
