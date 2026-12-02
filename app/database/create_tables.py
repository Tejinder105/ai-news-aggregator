import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sqlalchemy import inspect
from sqlalchemy.schema import AddConstraint, CreateColumn

from app.database.models import Base, Digest
from app.database.connection import engine


def create_tables():
    with engine.begin() as connection:
        Base.metadata.create_all(connection)
        table = Digest.__table__
        connection.exec_driver_sql("LOCK TABLE digests IN ACCESS EXCLUSIVE MODE")
        existing_columns = {column["name"] for column in inspect(connection).get_columns(table.name)}
        if "youtube_video_id" in existing_columns:
            return

        # Upgrade the original digest table in place. Generated columns link existing
        # rows automatically, and PostgreSQL checks every source before committing.
        for column in table.columns:
            if column.computed is not None:
                definition = CreateColumn(column).compile(dialect=connection.dialect)
                connection.exec_driver_sql(f"ALTER TABLE digests ADD COLUMN {definition}")
        for constraint in table.constraints:
            if constraint.name:
                connection.execute(AddConstraint(constraint))


if __name__ == "__main__":
    create_tables()
    print("Tables created successfully")

