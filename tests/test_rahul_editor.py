import sqlite3
from datetime import date, timedelta
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import db
import inventory as inv
import receipt_service

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app.py"
ITEMS = [{"name": "Milk", "quantity": 1, "unit": None, "raw_text": "MILK", "confidence": None}]


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", tmp_path / "editor.db")


def open_app(**state):
    """Open the whole app. state can set things in session_state first."""
    at = AppTest.from_file(str(APP), default_timeout=30)
    for key, value in state.items():
        at.session_state[key] = value
    at.run()
    assert not at.exception
    return at


def editor_script():
    """Show one screen of the My inventory pop-up on its own, without the rest of the app."""
    import streamlit as st

    import inventory
    from ui.inventory_editor import add_view, item_view, list_view

    rows = inventory.list_items()
    view = st.session_state.get("inventory_view", "list")
    chosen = [row for row in rows if row["id"] == st.session_state.get("inventory_item")]
    if view == "item" and chosen:
        item_view(chosen[0], rows)
    elif view == "add":
        add_view()
    else:
        list_view(rows)


def open_screen(view, item_id=None):
    """Open the pop-up on one screen: "list", "item" (with the item's id) or "add"."""
    at = AppTest.from_function(editor_script, default_timeout=30)
    at.session_state["inventory_view"] = view
    at.session_state["inventory_item"] = item_id
    at.run()
    assert not at.exception
    return at


def press(at, label):
    next(b for b in at.button if b.label.startswith(label)).click().run()
    assert not at.exception


def stock():
    return {r["name"]: r["quantity"] for r in inv.list_items()}


def reminders(at):
    """The "Heads up" messages in the chat so far."""
    return [m for m in at.session_state["messages"] if m["role"] == "reminder"]


def test_change_quantity_and_date_then_undo():
    inv.add_item("Milk", 3)
    at = open_screen("item", inv.get_item("milk")["id"])
    tomorrow = date.today() + timedelta(days=1)
    next(n for n in at.number_input if n.label == "How much you have").set_value(2.0)
    next(d for d in at.date_input if d.label == "Expiry date").set_value(tomorrow)
    press(at, "Save changes")
    row = inv.get_item("milk")
    assert (row["quantity"], row["expires_on"]) == (2, tomorrow.isoformat())

    # The change shows up in the chat with an Undo link
    chat = open_app(inventory_done=at.session_state["inventory_done"])
    press(chat, "Undo")
    assert stock() == {"milk": 3}
    assert inv.get_item("milk")["expires_on"] is None


@pytest.mark.parametrize(
    "problem, expected",
    [
        (None, "There is nothing to undo."),
        (inv.InventoryError("changed"),
         "I can't undo that, because your inventory changed in another way since."),
        (sqlite3.Error("locked"), "I couldn't undo just now. Please try again."),
    ],
)
def test_undo_says_what_happened(monkeypatch, problem, expected):
    if problem is not None:
        # A pretend undo that fails on purpose, to check the message the user sees
        def broken_undo(*args, **kwargs):
            raise problem

        monkeypatch.setattr(inv, "undo_last", broken_undo)
    chat = open_app(inventory_done="Updated Milk. You have 2.")
    press(chat, "Undo")
    assert chat.session_state["messages"][-1]["text"] == expected


def test_my_inventory_opens_on_the_first_tap():
    inv.add_item("Milk", 3)
    at = open_app()
    press(at, "My inventory")
    labels = [b.label for b in at.button]
    assert "+ Add an item" in labels
    assert "Change Milk" in [b.help for b in at.button]


def test_add_and_remove():
    at = open_screen("add")
    at.text_input(key="add_name").set_value("Bread").run()
    press(at, "Add item")
    assert stock() == {"bread": 1}

    at = open_screen("item", inv.get_item("bread")["id"])
    press(at, "Remove")
    assert stock() == {}


def test_invalid_new_item_changes_nothing():
    at = open_screen("add")
    press(at, "Add item")
    assert stock() == {}
    assert at.error[0].value == "Please type the item's name."


def test_reminder_shows_once_and_not_again_after_a_rename():
    tomorrow = date.today() + timedelta(days=1)
    inv.add_item("Milk", 1, expires_on=tomorrow)
    at = open_app()
    assert len(reminders(at)) == 1

    # Running the page again doesn't repeat it
    at.run()
    assert len(reminders(at)) == 1

    # Renaming the item doesn't repeat it either
    inv.edit_item("milk", unit="", new_name="Oat milk")
    at.run()
    assert len(reminders(at)) == 1

    # Once nothing is expiring, the same reminder can show again later
    inv.remove_item("oat milk", "")
    at.run()
    inv.add_item("Milk", 1, expires_on=tomorrow)
    at.run()
    assert len(reminders(at)) == 2


def test_rename_into_an_existing_item_combines_them():
    inv.add_item("Milk", 2)
    inv.add_item("Oat milk", 1)
    at = open_screen("item", inv.get_item("oat milk")["id"])
    next(t for t in at.text_input if t.label == "Item name").set_value("Milk")
    press(at, "Save changes")
    assert stock() == {"milk": 3}
    assert at.session_state["inventory_done"] == (
        "Renamed to Milk and combined it with the Milk you already had. You have 3."
    )


def test_zero_amount_removes_the_item():
    inv.add_item("Milk", 3)
    at = open_screen("item", inv.get_item("milk")["id"])
    next(n for n in at.number_input if n.label == "How much you have").set_value(0.0)
    press(at, "Save changes")
    assert stock() == {}
    assert at.session_state["inventory_done"] == "Removed Milk from your inventory."


def test_fingerprint_ignores_order_but_not_quantity():
    two = ITEMS + [dict(ITEMS[0], raw_text="EGGS")]
    assert receipt_service.receipt_fingerprint(two) == receipt_service.receipt_fingerprint(two[::-1])
    changed = [dict(ITEMS[0], quantity=2)]
    assert receipt_service.receipt_fingerprint(ITEMS) != receipt_service.receipt_fingerprint(changed)


def test_saving_a_receipt_again_needs_confirmation():
    mark = receipt_service.receipt_fingerprint(ITEMS)
    receipt_service.save_reviewed_items(ITEMS, fingerprint=mark)
    at = AppTest.from_file(str(APP), default_timeout=30)
    at.session_state["pending_items"] = [dict(ITEMS[0], id="2_0")]
    at.session_state["receipt_fingerprint"] = mark
    at.run()
    press(at, "Save 1")
    assert stock() == {"milk": 1}
    at.checkbox(key="repeat_2_0").check().run()
    press(at, "Save 1")
    assert stock() == {"milk": 2}


def test_app_listens_only_on_this_computer():
    config = (ROOT / ".streamlit" / "config.toml").read_text()
    assert 'address = "localhost"' in config


def test_popup_amounts_use_plurals():
    from ui.inventory_editor import amount_text
    assert amount_text(2, "carton") == "2 cartons"
    assert amount_text(1, "carton") == "1 carton"
    assert amount_text(1.5, "gallon") == "1.5 gallons"
    assert amount_text(3, None) == "3"
