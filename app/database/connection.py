import os
from sqlalchemy import create_engine
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import sessionmaker
from app.settings import load_settings

load_settings()

def get_database_url() -> URL:
    database_url = os.getenv("DATABASE_URL", "").strip()
    if database_url:
        try:
            url = make_url(database_url)
        except (ArgumentError, ValueError):
            raise ValueError("DATABASE_URL must be a valid PostgreSQL connection URL") from None
        if url.drivername == "postgres":
            url = url.set(drivername="postgresql")
        if url.drivername not in {"postgresql", "postgresql+psycopg2"}:
            raise ValueError("DATABASE_URL must use PostgreSQL with the psycopg2 driver")
        return url

    user = os.getenv("POSTGRES_USER", "postgres")
    password = os.getenv("POSTGRES_PASSWORD", "postgres")
    host = os.getenv("POSTGRES_HOST", "localhost")
    port = os.getenv("POSTGRES_PORT", "5432")
    db = os.getenv("POSTGRES_DB", "ai_news_aggregator")
    return URL.create("postgresql", username=user, password=password, host=host, port=int(port), database=db)

engine = create_engine(get_database_url())
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

def get_session():
    return SessionLocal()

