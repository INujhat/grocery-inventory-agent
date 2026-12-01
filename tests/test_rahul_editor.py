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


def open_app():
    at = AppTest.from_file(str(APP), default_timeout=30).run()
    assert not at.exception
    return at


def press(at, label):
    next(b for b in at.button if b.label.startswith(label)).click().run()
    assert not at.exception


def stock():
    return {r["name"]: r["quantity"] for r in inv.list_items()}


def test_change_quantity_and_date_then_undo():
    inv.add_item("Milk", 3)
    at = open_app()
    tomorrow = date.today() + timedelta(days=1)
    next(n for n in at.number_input if n.label == "Quantity").set_value(2.0)
    next(d for d in at.date_input if d.label.startswith("Expiry date for")).set_value(tomorrow)
    press(at, "Update")
    row = inv.get_item("milk")
    assert (row["quantity"], row["expires_on"]) == (2, tomorrow.isoformat())
    press(at, "Undo")
    assert stock() == {"milk": 3}
    assert inv.get_item("milk")["expires_on"] is None


def test_add_and_remove():
    at = open_app()
    at.text_input(key="new_name").set_value("Bread").run()
    press(at, "Add item")
    assert stock() == {"bread": 1}
    press(at, "Remove")
    assert stock() == {}


def test_invalid_new_item_changes_nothing():
    at = open_app()
    press(at, "Add item")
    assert stock() == {}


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
