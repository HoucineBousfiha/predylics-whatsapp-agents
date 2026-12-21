"""Database access (SQLAlchemy). SQLite locally, any SQLAlchemy URL in the cloud."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import BASE_DIR


class Base(DeclarativeBase):
    pass


def _absolute_sqlite_url(url: str) -> str:
    """`sqlite:///./local.db` is resolved from the project root, not the current directory."""
    prefix = "sqlite:///./"
    return f"sqlite:///{BASE_DIR / url.removeprefix(prefix)}" if url.startswith(prefix) else url


class Database:
    def __init__(self, url: str) -> None:
        url = _absolute_sqlite_url(url)
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        self.engine = create_engine(url, connect_args=connect_args)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)

    def session(self) -> Session:
        return self._sessions()

    def create_all(self) -> None:
        import app.common.dedupe  # noqa: F401  (registers the tables)

        Base.metadata.create_all(self.engine)

    def dispose(self) -> None:
        self.engine.dispose()
