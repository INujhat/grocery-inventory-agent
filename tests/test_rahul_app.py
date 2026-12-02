import sqlite3
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import db
import inventory
import receipt_service

APP = Path(__file__).resolve().parent.parent / "app.py"


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", tmp_path / "app.db")


def review(*names):
    """Open the app with a scanned receipt waiting for review."""
    at = AppTest.from_file(str(APP), default_timeout=30)
    at.session_state["pending_items"] = [
        {"id": "1_{}".format(i), "name": name, "quantity": 1, "unit": None,
         "raw_text": name, "confidence": None}
        for i, name in enumerate(names)
    ]
    return at.run()


def save(at):
    next(b for b in at.button if b.label.startswith("Save")).click().run()
    assert not at.exception


def test_save_writes_to_inventory():
    at = review("Eggs")
    save(at)
    assert [r["name"] for r in inventory.list_items()] == ["egg"]
    assert "Saved 1 item to" in at.session_state["messages"][-1]["text"]


@pytest.mark.parametrize("names", [("Eggs",), ("Eggs", "Milk")])
def test_blank_name_keeps_the_receipt(names):
    at = review(*names)
    at.text_input(key="name_1_0").set_value("  ").run()
    save(at)
    assert inventory.list_items() == []
    assert len(at.session_state["pending_items"]) == len(names)


def test_database_error_keeps_the_receipt(monkeypatch):
    def fail(items):
        raise sqlite3.OperationalError("locked")

    monkeypatch.setattr(receipt_service, "save_reviewed_items", fail)
    at = review("Eggs")
    save(at)
    assert at.session_state["pending_items"]


def upload_app():
    # AppTest cannot attach files, so replace the message box with one that sends a photo.
    import runpy
    from types import SimpleNamespace

    import streamlit as st

    import receipt_service

    real = st.chat_input, receipt_service.scan_receipt
    photo = SimpleNamespace(name="second.jpg")
    st.chat_input = lambda *a, **k: SimpleNamespace(text="", files=[photo])
    receipt_service.scan_receipt = lambda upload: [
        {"name": "Bread", "quantity": 1, "unit": None, "raw_text": "BREAD", "confidence": None}
    ]
    try:
        runpy.run_path(st.session_state["app"])
    finally:
        st.chat_input, receipt_service.scan_receipt = real


@pytest.mark.parametrize("waiting, expected", [(None, "Bread"), ("Eggs", "Eggs")])
def test_new_upload_does_not_replace_unsaved_receipt(waiting, expected):
    at = AppTest.from_function(upload_app, default_timeout=30)
    at.session_state["app"] = str(APP)
    if waiting:
        at.session_state["pending_items"] = [
            {"id": "0_0", "name": waiting, "quantity": 1, "unit": None,
             "raw_text": waiting, "confidence": None}
        ]
    at.run()
    assert not at.exception
    assert [i["name"] for i in at.session_state["pending_items"]] == [expected]


def test_receipt_save_offers_undo_and_undo_removes_the_items():
    at = review("Eggs", "Milk")
    save(at)
    assert at.session_state["messages"][-1]["can_undo"] is True
    next(b for b in at.button if b.label == "Undo").click().run()
    assert not at.exception
    assert inventory.list_items() == []
