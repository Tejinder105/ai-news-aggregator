import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sqlalchemy import create_engine, inspect
from sqlalchemy.schema import AddConstraint, CreateColumn

from app.database.models import AnthropicArticle, Base, Digest, OpenAIArticle, YouTubeVideo
from app.database.connection import engine, get_migration_database_url


def _bootstrap_news_tables(connection):
    tables = [model.__table__ for model in (YouTubeVideo, OpenAIArticle, AnthropicArticle, Digest)]
    Base.metadata.create_all(connection, tables=tables)
    table = Digest.__table__
    existing_columns = {column["name"] for column in inspect(connection).get_columns(table.name)}
    if all(column.name in existing_columns for column in table.columns if column.computed is not None):
        return

    # The original digest schema predates generated foreign-key columns.
    connection.exec_driver_sql("LOCK TABLE digests IN ACCESS EXCLUSIVE MODE")
    for column in table.columns:
        if column.computed is not None and column.name not in existing_columns:
            definition = CreateColumn(column).compile(dialect=connection.dialect)
            connection.exec_driver_sql(f"ALTER TABLE digests ADD COLUMN {definition}")
    existing_constraints = {
        item["name"] for item in inspect(connection).get_foreign_keys(table.name)
    } | {
        item["name"] for item in inspect(connection).get_check_constraints(table.name)
    }
    for constraint in table.constraints:
        if constraint.name and constraint.name not in existing_constraints:
            connection.execute(AddConstraint(constraint))


def create_tables(database_engine=None):
    database_engine = engine if database_engine is None else database_engine
    with database_engine.begin() as connection:
        # Serialize schema initialization across the web service and worker.
        connection.exec_driver_sql("SELECT pg_advisory_xact_lock(80124, 1)")
        connection.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version integer PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
        applied = set(connection.exec_driver_sql("SELECT version FROM schema_migrations").scalars())
        if 1 not in applied:
            _bootstrap_news_tables(connection)
            connection.exec_driver_sql("INSERT INTO schema_migrations (version) VALUES (1)")
        for version, filename in (
            (2, "0002_subscriptions.sql"),
            (3, "0003_reader_portal.sql"),
            (4, "0004_shared_digests.sql"),
        ):
            if version in applied:
                continue
            script = Path(__file__).with_name("migrations") / filename
            connection.exec_driver_sql(script.read_text(encoding="utf-8"))
            connection.exec_driver_sql("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))


if __name__ == "__main__":
    migration_engine = create_engine(get_migration_database_url())
    try:
        create_tables(migration_engine)
    finally:
        migration_engine.dispose()
    print("Tables created successfully")

