"""Database access (SQLAlchemy). SQLite locally, any SQLAlchemy URL in the cloud."""

from __future__ import annotations

from sqlalchemy import create_engine, event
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
        sqlite = url.startswith("sqlite")
        connect_args = {"check_same_thread": False, "timeout": 15} if sqlite else {}
        self.engine = create_engine(url, connect_args=connect_args)
        if sqlite:
            _serialize_sqlite_writes(self.engine)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)

    def session(self) -> Session:
        return self._sessions()

    def create_all(self) -> None:
        import app.common.dedupe  # noqa: F401  (registers the tables)
        import app.ex1_orders.models  # noqa: F401
        import app.ex2_medical.models  # noqa: F401

        Base.metadata.create_all(self.engine)

    def dispose(self) -> None:
        self.engine.dispose()


def _serialize_sqlite_writes(engine) -> None:
    """SQLite starts transactions lazily, so two concurrent "read then write" transactions can
    deadlock (SQLITE_BUSY). BEGIN IMMEDIATE takes the write lock up front: concurrent
    confirmations wait their turn instead of failing. (Postgres in the cloud doesn't need it.)"""

    @event.listens_for(engine, "connect")
    def _disable_pysqlite_transactions(dbapi_connection, _record):
        dbapi_connection.isolation_level = None

    @event.listens_for(engine, "begin")
    def _begin_immediate(connection):
        connection.exec_driver_sql("BEGIN IMMEDIATE")
