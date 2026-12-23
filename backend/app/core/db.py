from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


def _make_engine(url: str):
    # pre_ping replaces connections the server closed (Neon drops them when it scales to zero);
    # recycle keeps connections younger than Neon's idle timeout; connect_timeout bounds a cold start.
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5, pool_recycle=300,
                         connect_args={"connect_timeout": 15})


engine = _make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def get_db() -> Iterator[Session]:
    """One session per request. Services decide where transactions commit."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
