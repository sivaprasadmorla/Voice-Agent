from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from sqlite3 import SQLITE_BUSY, SQLITE_LOCKED
from threading import Lock

from sqlalchemy import URL, create_engine, event, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import sessionmaker

from ..services.errors import DatabaseBusy
from .models import Base


def utc_now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


class Database:
    def __init__(self, path: Path):
        self.path = path
        self.engine = create_engine(
            URL.create("sqlite", database=str(path)),
            connect_args={"timeout": 5},
        )
        self._open = sessionmaker(self.engine, expire_on_commit=False)
        self._initialized = False
        self._lock = Lock()

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys = ON")

    def initialize(self) -> None:
        with self._lock:
            if not self._initialized:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                Base.metadata.create_all(self.engine)
                self._initialized = True

    @contextmanager
    def read(self):
        self.initialize()
        with self._open() as db:
            yield db

    @contextmanager
    def write(self):
        try:
            with self.read() as db:
                db.execute(text("BEGIN IMMEDIATE"))
                yield db
                db.commit()
        except OperationalError as exc:
            if getattr(exc.orig, "sqlite_errorcode", 0) & 255 in (SQLITE_BUSY, SQLITE_LOCKED):
                raise DatabaseBusy("The appointment database is busy. Retry in a moment.") from exc
            raise
