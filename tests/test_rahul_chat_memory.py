from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

import chat_assistant as chat
import db
import inventory as inv

APP = Path(__file__).resolve().parent.parent / "app.py"


@pytest.fixture
def path(tmp_path):
    return tmp_path / "memory.db"


def talk(path, *messages):
    pending = None
    for message in messages:
        reply = chat.handle_message(message, db_path=path, pending=pending)
        pending = reply.get("pending")
    return reply


def stock(path):
    return {r["name"]: r["quantity"] for r in inv.list_items(path)}


@pytest.mark.parametrize(
    "answer",
    ["yes", "Yes please", "yep", "deep yogurt", "yes, deep yogurt", "1",
     "yes it is deep yogurt. I have used it half."],
)
def test_confirming_a_similar_item(path, answer):
    inv.add_item("DEEP YOGURT", 1, db_path=path)
    asked = talk(path, "I have used half yogurt")
    assert "Do you mean DEEP YOGURT?" in asked["reply"]
    assert not asked["changed"] and stock(path) == {"deep yogurt": 1}
    done = talk(path, "I have used half yogurt", answer)
    assert done["changed"] and "pending" not in done
    assert stock(path) == {"deep yogurt": 0.5}


@pytest.mark.parametrize(
    "request_text, left",
    [("used half the yogurt", 2), ("used 1 yogurt", 3), ("I used all the yogurt", 0),
     ("remove yogurt", None)],
)
def test_the_original_request_is_carried_out(path, request_text, left):
    inv.add_item("DEEP YOGURT", 4, db_path=path)
    talk(path, request_text, "yes")
    assert stock(path) == ({} if left is None else {"deep yogurt": left})


@pytest.mark.parametrize(
    "answers",
    [("no",), ("cancel",), ("what do I have?", "yes"), ("banana",), ("banana", "yes"),
     ("no", "yes"), ("yes, but not that one",), ("yes. throw it all out",),
     ("don't",), ("2",)],
)
def test_anything_else_changes_nothing(path, answers):
    inv.add_item("DEEP YOGURT", 1, db_path=path)
    reply = talk(path, "used half yogurt", *answers)
    assert not reply["changed"]
    assert stock(path) == {"deep yogurt": 1}


def test_several_matches_need_a_choice(path):
    inv.add_item("deep yogurt", 1, db_path=path)
    inv.add_item("greek yogurt", 2, db_path=path)
    again = talk(path, "used 1 yogurt", "yes")
    assert "Which one" in again["reply"] and not again["changed"]
    talk(path, "used 1 yogurt", "yes", "greek yogurt")
    assert stock(path) == {"deep yogurt": 1, "greek yogurt": 1}


def test_a_new_request_replaces_the_question(path):
    inv.add_item("deep yogurt", 1, db_path=path)
    talk(path, "used half yogurt", "add 2 eggs", "yes")
    assert stock(path) == {"deep yogurt": 1, "egg": 2}


def test_item_removed_before_the_answer(path):
    inv.add_item("deep yogurt", 1, db_path=path)
    asked = talk(path, "used half yogurt")
    inv.remove_item("deep yogurt", db_path=path)
    reply = chat.handle_message("yes", db_path=path, pending=asked["pending"])
    assert not reply["changed"]


def typing_app():
    # AppTest support for the message box varies by Streamlit version, so replace it.
    import runpy
    from types import SimpleNamespace

    import streamlit as st

    real = st.chat_input
    text = st.session_state.pop("typed", None)
    st.chat_input = lambda *a, **k: text and SimpleNamespace(text=text, files=[])
    try:
        runpy.run_path(st.session_state["app"])
    finally:
        st.chat_input = real


def test_app_remembers_the_question(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", tmp_path / "app.db")
    inv.add_item("DEEP YOGURT", 1)
    at = AppTest.from_function(typing_app, default_timeout=30)
    at.session_state["app"] = str(APP)
    for message in ("I have used half yogurt", "yes"):
        at.session_state["typed"] = message
        at.run()
        assert not at.exception
    assert inv.list_items()[0]["quantity"] == 0.5
