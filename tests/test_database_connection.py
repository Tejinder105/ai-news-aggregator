import os
import unittest
from unittest.mock import patch

from app.database.connection import get_database_url


class DatabaseConnectionTest(unittest.TestCase):
    def test_render_url_takes_precedence_and_preserves_options(self):
        with patch.dict(os.environ, {
            "DATABASE_URL": "postgres://user:p%40ss@render-db/news?sslmode=require",
            "POSTGRES_HOST": "localhost",
        }, clear=True):
            url = get_database_url()
        self.assertEqual(url.drivername, "postgresql")
        self.assertEqual(url.host, "render-db")
        self.assertEqual(url.password, "p@ss")
        self.assertEqual(url.query["sslmode"], "require")

    def test_local_postgres_settings_still_work(self):
        with patch.dict(os.environ, {
            "POSTGRES_HOST": "localhost", "POSTGRES_PORT": "5433", "POSTGRES_DB": "local_news",
        }, clear=True):
            url = get_database_url()
        self.assertEqual((url.host, url.port, url.database), ("localhost", 5433, "local_news"))

    def test_invalid_url_does_not_echo_secret(self):
        with patch.dict(os.environ, {"DATABASE_URL": "unparseable-password"}, clear=True):
            with self.assertRaisesRegex(ValueError, "^DATABASE_URL must be a valid PostgreSQL connection URL$"):
                get_database_url()
