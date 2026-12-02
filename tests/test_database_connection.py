import os
import unittest
from unittest.mock import patch

from app.database.connection import get_database_url, get_migration_database_url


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

    def test_neon_uses_pool_for_queries_and_direct_for_migrations(self):
        with patch.dict(os.environ, {
            "DATABASE_URL": "postgresql://app:query@db-pooler.neon.tech/news?sslmode=require",
            "DATABASE_URL_UNPOOLED": "postgresql://owner:migrate@db.neon.tech/news?sslmode=require",
        }, clear=True):
            self.assertEqual(get_database_url().host, "db-pooler.neon.tech")
            migration_url = get_migration_database_url()
        self.assertEqual(migration_url.host, "db.neon.tech")
        self.assertEqual(migration_url.username, "owner")

    def test_migration_url_cannot_switch_a_local_override_to_neon(self):
        with patch.dict(os.environ, {
            "DATABASE_URL": "postgresql://postgres@localhost/local_news",
            "DATABASE_URL_UNPOOLED": "postgresql://owner@db.neon.tech/news",
        }, clear=True):
            self.assertEqual(get_migration_database_url(), get_database_url())
