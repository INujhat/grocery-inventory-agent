import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import chat_assistant as chat
import db
import inventory as inv
import receipt_service

APP = Path(__file__).resolve().parent.parent / "app.py"
TODAY = date(2026, 12, 1)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "expiry.db"


@pytest.fixture
def fixed_today(monkeypatch):
    monkeypatch.setattr(chat, "_today", lambda: TODAY)


def say(path, message, pending=None):
    return chat.handle_message(message, db_path=path, pending=pending)


def expiry(path, name="milk"):
    return inv.get_item(name, db_path=path)["expires_on"]


def test_old_database_is_upgraded_without_losing_data(path):
    old = sqlite3.connect(str(path))
    old.execute(
        "CREATE TABLE inventory (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, "
        "display_name TEXT NOT NULL, quantity REAL NOT NULL, unit TEXT NOT NULL DEFAULT '', "
        "source TEXT NOT NULL, updated_at TEXT NOT NULL, UNIQUE (name, unit))"
    )
    old.execute("INSERT INTO inventory VALUES (1, 'milk', 'Milk', 2, '', 'manual', 't')")
    old.commit()
    old.close()
    db.init_db(path)
    db.init_db(path)
    row = inv.get_item("milk", db_path=path)
    assert (row["quantity"], row["expires_on"]) == (2, None)


@pytest.mark.parametrize("bad", ["tomorrow", "2026-13-01", "20261201", 5])
def test_invalid_dates_are_rejected(path, bad):
    with pytest.raises(ValueError):
        inv.add_item("milk", db_path=path, expires_on=bad)
    assert inv.list_items(path) == []


def test_merge_keeps_earliest_date_and_zero_clears_it(path):
    inv.add_item("milk", db_path=path, expires_on="2026-12-10")
    inv.add_item("milk", db_path=path)
    inv.add_item("milk", db_path=path, expires_on="2026-12-20")
    assert expiry(path) == "2026-12-10"
    inv.add_item("milk", db_path=path, expires_on=date(2026, 12, 5))
    assert expiry(path) == "2026-12-05"
    inv.update_quantity("milk", set_to=0, db_path=path)
    assert expiry(path) is None
    inv.add_item("milk", db_path=path, expires_on="2026-12-30")
    assert expiry(path) == "2026-12-30"


def test_expiring_items(path):
    for name, days in (("old", -2), ("today", 0), ("soon", 3), ("later", 4)):
        inv.add_item(name, db_path=path, expires_on=TODAY + timedelta(days=days))
    inv.add_item("undated", db_path=path)
    inv.add_item("empty", 0, db_path=path, expires_on=TODAY)
    names = [r["name"] for r in inv.expiring_items(3, today=TODAY, db_path=path)]
    assert names == ["old", "today", "soon"]


@pytest.mark.parametrize(
    "text, expected",
    [("today", "2026-12-01"), ("tomorrow", "2026-12-02"), ("in 3 days", "2026-12-04"),
     ("in two weeks", "2026-12-15"), ("dec 5", "2026-12-05"), ("5th december", "2026-12-05"),
     ("12/5", "2026-12-05"), ("jan 5", "2027-01-05"), ("nov 28", "2026-11-28"),
     ("2027-02-01", "2027-02-01"), ("december 5, 2027", "2027-12-05"),
     ("feb 30", None), ("13/1", None), ("soon", None), ("in many days", None)],
)
def test_parse_date(fixed_today, text, expected):
    result = chat.parse_date(text)
    assert (result and result.isoformat()) == expected


@pytest.mark.parametrize(
    "message",
    ["milk expires Dec 5", "The milk expires on 12/5", "set expiry of milk to 2026-12-05",
     "my milk will expire in 4 days", "milk expiry date is dec 5",
     "the expiry date of milk is dec 5", "expiry of milk is in 4 days"],
)
def test_set_expiry_in_chat(path, fixed_today, message):
    inv.add_item("milk", db_path=path)
    reply = say(path, message)
    assert (reply["action"], reply["changed"]) == ("expiry", True)
    assert expiry(path) == "2026-12-05"


def test_add_with_expiry_and_ask_about_it(path, fixed_today):
    say(path, "add 2 cartons of milk that expire tomorrow")
    assert expiry(path) == "2026-12-02"
    assert "expires tomorrow" in say(path, "when does the milk expire?")["reply"]
    assert "expires tomorrow" in say(path, "what's expiring soon?")["reply"]
    assert "expires tomorrow" in say(path, "list my inventory")["reply"]
    assert "milk" in say(path, "do I have expiring food?")["reply"]
    assert "tomorrow" in say(path, "what is the expiry date of milk?")["reply"]
    assert say(path, "clear the expiry date of milk")["changed"]
    assert expiry(path) is None
    assert "No expiry dates" in say(path, "anything expiring?")["reply"]


@pytest.mark.parametrize(
    "message",
    ["milk expires someday", "does milk expire tomorrow?", "milk does not expire tomorrow",
     "add milk that expires whenever", "bread expires tomorrow", "it expires tomorrow",
     "milk and eggs expire tomorrow"],
)
def test_unclear_expiry_messages_change_nothing(path, fixed_today, message):
    inv.add_item("milk", db_path=path)
    assert not say(path, message)["changed"]
    assert [(r["name"], r["quantity"], r["expires_on"]) for r in inv.list_items(path)] == [
        ("milk", 1, None)
    ]


def test_follow_up_keeps_the_date(path, fixed_today):
    inv.add_item("DEEP YOGURT", db_path=path)
    asked = say(path, "yogurt expires Dec 5")
    assert "Do you mean DEEP YOGURT?" in asked["reply"] and not asked["changed"]
    assert say(path, "yes", asked["pending"])["changed"]
    assert expiry(path, "deep yogurt") == "2026-12-05"


def test_reviewed_receipt_saves_the_date(path):
    receipt_service.save_reviewed_items(
        [{"name": "Milk", "quantity": 1, "expires_on": TODAY}], db_path=path
    )
    assert expiry(path) == "2026-12-01"


def test_app_saves_date_and_shows_reminder(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", tmp_path / "app.db")
    at = AppTest.from_file(str(APP), default_timeout=30)
    at.session_state["pending_items"] = [
        {"id": "1_0", "name": "Milk", "quantity": 1, "unit": None, "raw_text": "MILK",
         "confidence": None}
    ]
    at.run()
    # No "Heads up" bubble before anything is saved
    assert not any("Heads up" in m.value for m in at.markdown)
    tomorrow = date.today() + timedelta(days=1)
    # The date box is hidden until "+ Add expiry" is tapped, so the card stays short
    assert not any(d.key == "expiry_1_0" for d in at.date_input)
    next(b for b in at.button if b.label == "+ Add expiry").click().run()
    at.date_input(key="expiry_1_0").set_value(tomorrow).run()
    next(b for b in at.button if b.label.startswith("Save")).click().run()
    assert not at.exception
    assert expiry(None) == tomorrow.isoformat()
    # The "Heads up" bubble shows the reminder
    assert any(
        "Heads up" in m.value and "Milk expires tomorrow" in m.value for m in at.markdown
    )


def test_remove_expiry_clears_the_date(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", tmp_path / "app.db")
    at = AppTest.from_file(str(APP), default_timeout=30)
    at.session_state["pending_items"] = [
        {"id": "1_0", "name": "Milk", "quantity": 1, "unit": None, "raw_text": "MILK",
         "confidence": None}
    ]
    at.run()
    # Open the date box and pick a date
    next(b for b in at.button if b.label == "+ Add expiry").click().run()
    at.date_input(key="expiry_1_0").set_value(date.today() + timedelta(days=1)).run()
    # "Remove expiry" clears the date and closes the box again
    next(b for b in at.button if b.label == "Remove expiry").click().run()
    assert not at.exception
    assert not any(d.key == "expiry_1_0" for d in at.date_input)
    assert any(b.label == "+ Add expiry" for b in at.button)
    # Saving now keeps the item without a date
    next(b for b in at.button if b.label.startswith("Save")).click().run()
    assert not at.exception
    assert expiry(None) is None
