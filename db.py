"""SQLite schema and connection handling for the grocery inventory."""

import sqlite3
from contextlib import contextmanager
from pathlib import Path

DEFAULT_DB_PATH = Path(__file__).resolve().parent / "inventory.db"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS inventory (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL CHECK (name <> ''),
    display_name TEXT NOT NULL,
    quantity     REAL NOT NULL CHECK (quantity >= 0),
    -- An empty string means "no unit". NULLs would not collide in the unique index.
    unit         TEXT NOT NULL DEFAULT '',
    source       TEXT NOT NULL CHECK (source IN ('receipt', 'chat', 'manual')),
    updated_at   TEXT NOT NULL,
    UNIQUE (name, unit)
)
"""


def _open(db_path):
    path = DEFAULT_DB_PATH if db_path is None else db_path
    # Autocommit mode, so that connect() controls transactions explicitly.
    connection = sqlite3.connect(str(path), isolation_level=None)
    connection.row_factory = sqlite3.Row
    return connection


def init_db(db_path=DEFAULT_DB_PATH):
    """Create the database and inventory table if they do not exist."""
    connection = _open(db_path)
    try:
        connection.execute(_SCHEMA)
    finally:
        connection.close()


@contextmanager
def connect(db_path=None):
    """Yield a connection inside one write transaction.

    The transaction commits if the block succeeds and rolls back if it raises.
    The write lock is taken at the start, so read-then-update sequences are safe.
    The connection is always closed.
    """
    path = DEFAULT_DB_PATH if db_path is None else db_path
    init_db(path)
    connection = _open(path)
    try:
        connection.execute("BEGIN IMMEDIATE")
        try:
            yield connection
        except BaseException:
            connection.rollback()
            raise
        connection.commit()
    finally:
        connection.close()
