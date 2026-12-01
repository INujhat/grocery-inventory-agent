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
    expires_on   TEXT,           -- YYYY-MM-DD, or NULL if unknown
    UNIQUE (name, unit)
)
"""


# Each purchase of an item, so that it can have its own expiry date; the amounts
# held under a name to undo the last change; and the receipts already saved.
_EXTRA_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS batches (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        item_id    INTEGER NOT NULL,
        quantity   REAL NOT NULL CHECK (quantity > 0),
        expires_on TEXT,
        added_at   TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS history (
        id          INTEGER PRIMARY KEY AUTOINCREMENT,
        description TEXT NOT NULL,
        before      TEXT NOT NULL,
        after       TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS receipts (
        fingerprint TEXT PRIMARY KEY,
        saved_at    TEXT NOT NULL
    )
    """,
)


def _open(db_path):
    path = DEFAULT_DB_PATH if db_path is None else db_path
    # Autocommit mode, so that connect() controls transactions explicitly.
    connection = sqlite3.connect(str(path), isolation_level=None)
    connection.row_factory = sqlite3.Row
    return connection


def _upgrade(connection):
    """Add columns that databases created by earlier versions do not have."""
    columns = {row["name"] for row in connection.execute("PRAGMA table_info(inventory)")}
    if "expires_on" not in columns:
        try:
            connection.execute("ALTER TABLE inventory ADD COLUMN expires_on TEXT")
        except sqlite3.OperationalError as error:
            # Another connection may have added it in the meantime.
            if "duplicate column" not in str(error):
                raise


def init_db(db_path=DEFAULT_DB_PATH):
    """Create the database and its tables if they do not exist."""
    connection = _open(db_path)
    try:
        connection.execute(_SCHEMA)
        _upgrade(connection)
        for statement in _EXTRA_SCHEMA:
            connection.execute(statement)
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
