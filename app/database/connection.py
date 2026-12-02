import os
from sqlalchemy import create_engine
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import sessionmaker
from app.settings import load_settings

load_settings()

def _parse_database_url(value: str, setting: str) -> URL:
    try:
        url = make_url(value)
    except (ArgumentError, ValueError):
        raise ValueError(f"{setting} must be a valid PostgreSQL connection URL") from None
    if url.drivername == "postgres":
        url = url.set(drivername="postgresql")
    if url.drivername not in {"postgresql", "postgresql+psycopg2"}:
        raise ValueError(f"{setting} must use PostgreSQL with the psycopg2 driver")
    return url


def get_database_url() -> URL:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url:
        return _parse_database_url(database_url, "DATABASE_URL")

    user = os.getenv("POSTGRES_USER", "postgres")
    password = os.getenv("POSTGRES_PASSWORD", "postgres")
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "ai_news_aggregator")
    return URL.create("postgresql", username=user, password=password, host=host, port=int(port), database=db)

def get_migration_database_url() -> URL:
    url = get_database_url()
    host = url.host or ""
    if not host.endswith(".neon.tech") or "-pooler." not in host:
        return url

    direct_host = host.replace("-pooler.", ".", 1)
    direct = os.getenv("DATABASE_URL_UNPOOLED", "").strip()
    if direct:
        direct_url = _parse_database_url(direct, "DATABASE_URL_UNPOOLED")
        if direct_url.host == direct_host and direct_url.database == url.database:
            return direct_url
    return url.set(host=direct_host)


engine = create_engine(get_database_url())
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def get_session():
    return SessionLocal()

