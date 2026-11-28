import sqlite3

import pytest

import db

INSERT = (
    "INSERT INTO inventory (name, display_name, quantity, unit, source, updated_at) "
    "VALUES (?, ?, ?, ?, ?, ?)"
)
MILK = ("milk", "Milk", 1, "", "manual", "2026-01-01T00:00:00+00:00")


@pytest.fixture
def path(tmp_path):
    return tmp_path / "test.db"


def count(path):
    with db.connect(path) as connection:
        return connection.execute("SELECT COUNT(*) FROM inventory").fetchone()[0]


def test_init_db_is_idempotent_and_keeps_data(path):
    db.init_db(path)
    with db.connect(path) as connection:
        connection.execute(INSERT, MILK)
    db.init_db(path)
    assert count(path) == 1


def test_default_path_is_resolved_at_call_time(path, monkeypatch):
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", path)
    with db.connect() as connection:
        connection.execute(INSERT, MILK)
    assert count(path) == 1


def test_failed_block_rolls_back(path):
    with pytest.raises(RuntimeError):
        with db.connect(path) as connection:
            connection.execute(INSERT, MILK)
            raise RuntimeError("boom")
    assert count(path) == 0


def test_connection_is_closed_after_block(path):
    with db.connect(path) as connection:
        pass
    with pytest.raises(sqlite3.ProgrammingError):
        connection.execute("SELECT 1")


@pytest.mark.parametrize(
    "row",
    [
        ("", "x", 1, "", "manual", "t"),
        ("milk", "Milk", -1, "", "manual", "t"),
        ("milk", "Milk", 1, "", "unknown", "t"),
        ("milk", "Milk", 1, None, "manual", "t"),
    ],
)
def test_constraints_reject_invalid_rows(path, row):
    with pytest.raises(sqlite3.IntegrityError):
        with db.connect(path) as connection:
            connection.execute(INSERT, row)


def test_name_and_unit_are_unique_together(path):
    with db.connect(path) as connection:
        connection.execute(INSERT, MILK)
        connection.execute(INSERT, ("milk", "Milk", 1, "carton", "manual", "t"))
    with pytest.raises(sqlite3.IntegrityError):
        with db.connect(path) as connection:
            connection.execute(INSERT, MILK)
