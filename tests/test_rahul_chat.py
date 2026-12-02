import subprocess
import sys
from pathlib import Path

import pytest

import chat_assistant as chat
import inventory as inv


@pytest.fixture
def path(tmp_path):
    return tmp_path / "test.db"


def say(path, message):
    reply = chat.handle_message(message, db_path=path)
    assert set(reply) - {"pending"} == {"reply", "action", "changed"}
    return reply


def stock(path):
    return {(r["name"], r["unit"]): r["quantity"] for r in inv.list_items(path)}


@pytest.mark.parametrize(
    "message, action, name, quantity, unit",
    [
        ("Do I have milk?", "query", "milk", None, None),
        ("do we have any eggs left", "query", "eggs", None, None),
        ("How many eggs do I have?", "query", "eggs", None, None),
        ("how much milk is left", "query", "milk", None, None),
        ("How many cartons of milk do I have?", "query", "milk", None, "carton"),
        ("Add 2 cartons of milk", "add", "milk", 2, "carton"),
        ("I bought a dozen eggs", "add", "eggs", 12, None),
        ("Can you add bread to my list?", "add", "bread", None, None),
        ("add 1.5 lbs of ground beef", "add", "ground beef", 1.5, "lb"),
        ("add 500g flour", "add", "flour", 500, "g"),
        ("add two more apples please", "add", "apples", 2, None),
        ("add twenty one eggs", "add", "eggs", 21, None),
        ("add thirty-five eggs", "add", "eggs", 35, None),
        ("add a half dozen eggs", "add", "eggs", 6, None),
        ("add half a dozen eggs", "add", "eggs", 6, None),
        ("add another egg", "add", "egg", 1, None),
        ("I got 3 limes", "add", "limes", 3, None),
        ("do I have enough eggs for 2 people", "query", "eggs", None, None),
        ("how many do I have", "list", "", None, None),
        ("add 2% milk", "add", "2% milk", None, None),
        ("add can opener", "add", "can opener", None, None),
        ("add half and half", "add", "half and half", None, None),
        ("I used 1 carton of milk", "use", "milk", 1, "carton"),
        ("used half a loaf of bread", "use", "bread", 0.5, "loaf"),
        ("We ate 3 eggs for breakfast", "use", "eggs", 3, None),
        ("I’ve used 1/2 cup of rice", "use", "rice", 0.5, "cup"),
        ("remove milk", "remove", "milk", None, None),
        ("throw the lettuce away", "remove", "lettuce", None, None),
        ("List my inventory", "list", "", None, None),
        ("what do I have?", "list", "", None, None),
        ("what's in the fridge", "list", "", None, None),
        ("show me everything", "list", "", None, None),
        ("help", "help", "", None, None),
        ("?", "help", "", None, None),
        ("what's the weather", "unknown", "", None, None),
    ],
)
def test_parse_intent(message, action, name, quantity, unit):
    intent = chat.parse_intent(message)
    assert (intent.action, intent.name, intent.quantity, intent.unit) == (
        action, name, quantity, unit
    )


def test_required_flow(path):
    assert say(path, "Add 2 cartons of milk")["changed"]
    answer = say(path, "Do I have milk?")
    assert answer["reply"] == "Yes. milk: 2 cartons."
    used = say(path, "I used 1 carton of milk")
    assert (used["action"], used["changed"]) == ("use", True)
    assert "1 carton left" in used["reply"]
    assert "milk: 1 carton" in say(path, "list everything")["reply"]
    assert stock(path) == {("milk", "carton"): 1}


def test_chat_source_is_recorded(path):
    say(path, "add eggs")
    assert inv.get_item("egg", db_path=path)["source"] == "chat"


def test_query_missing_out_and_similar(path):
    assert "isn't in your inventory" in say(path, "do I have milk")["reply"]
    inv.add_item("Whole Milk", 1, db_path=path)
    assert "Whole Milk: 1" in say(path, "do I have milk")["reply"]
    inv.add_item("eggs", 0, db_path=path)
    assert "out of eggs" in say(path, "do I have eggs?")["reply"]


def test_ambiguity_hint_is_a_working_command(path):
    inv.add_item("milk", 1, "carton", db_path=path)
    inv.add_item("milk", 2, db_path=path)
    assert "'remove the carton of milk'" in say(path, "remove milk")["reply"]
    say(path, "remove the carton of milk")
    assert stock(path) == {("milk", None): 2}


@pytest.mark.parametrize(
    "stored, asked",
    [("A-AVOCADOS EACH HASS", "avocados"), ("FLAT ANCHOVIES 2 OZ TIN", "anchovies")],
)
def test_receipt_names_are_suggested_but_not_changed(path, stored, asked):
    inv.add_item(stored, 3, db_path=path)
    assert stored in say(path, "Do I have {}?".format(asked))["reply"]
    assert not say(path, "remove {}".format(asked))["changed"]
    assert len(stock(path)) == 1


@pytest.mark.parametrize(
    "message, left",
    [
        ("I used half the milk", 1),
        ("I used half of the milk", 1),
        ("milk is half used", 1),
        ("the milk is half gone", 1),
        ("half of the milk is gone", 1),
        ("half used milk", 1),
        ("I used a quarter of the milk", 1.5),
        ("remove half the milk", 1),
        ("I used half a carton of milk", 1.5),
        ("I used half the carton of milk", 1.5),
    ],
)
def test_partial_use_updates_inventory(path, message, left):
    inv.add_item("milk", 2, "carton", db_path=path)
    assert say(path, message)["changed"]
    assert stock(path) == {("milk", "carton"): left}


@pytest.mark.parametrize(
    "message",
    ["add half the milk", "is the milk half used?", "the milk is not half used",
     "I didn't use half the milk"],
)
def test_partial_phrases_that_must_not_change_stock(path, message):
    inv.add_item("milk", 2, "carton", db_path=path)
    assert not say(path, message)["changed"]
    assert stock(path) == {("milk", "carton"): 2}


def test_numeric_unit_is_not_shown(path):
    with inv.db.connect(path) as connection:
        connection.execute(
            "INSERT INTO inventory (name, display_name, quantity, unit, source, updated_at) "
            "VALUES ('yogurt', 'Yogurt', 2, '2', 'receipt', 't')"
        )
    assert "Yogurt: 2\n" in say(path, "list")["reply"] + "\n"


def test_empty_list(path):
    assert "empty" in say(path, "list")["reply"]


def test_container_unit_matches_item_without_unit(path):
    inv.add_item("milk", 2, db_path=path)
    assert say(path, "I used 1 carton of milk")["changed"]
    assert say(path, "add 1 carton of milk")["changed"]
    assert stock(path) == {("milk", None): 2}


@pytest.mark.parametrize("message", ["used 1 slice of bread", "used 1 lb of bread"])
def test_incompatible_unit_changes_nothing(path, message):
    inv.add_item("bread", 1, db_path=path)
    assert not say(path, message)["changed"]
    assert stock(path) == {("bread", None): 1}


def test_add_without_unit_joins_existing_row(path):
    inv.add_item("milk", 1, "carton", db_path=path)
    say(path, "add 2 milk")
    assert stock(path) == {("milk", "carton"): 3}


def test_overuse(path):
    inv.add_item("eggs", 2, db_path=path)
    reply = say(path, "I used 5 eggs")
    assert not reply["changed"]
    assert "only have 2" in reply["reply"]
    assert stock(path) == {("egg", None): 2}


@pytest.mark.parametrize(
    "message",
    ["I used all the eggs", "used up the eggs", "I finished the eggs",
     "we're out of eggs", "I ran out of eggs", "I used the last of the eggs",
     "used the last egg"],
)
def test_use_everything(path, message):
    inv.add_item("eggs", 4, db_path=path)
    assert say(path, message)["changed"]
    assert stock(path) == {("egg", None): 0}
    assert not say(path, message)["changed"]


def test_remove_item(path):
    inv.add_item("eggs", 4, db_path=path)
    assert say(path, "remove the eggs from my inventory")["changed"]
    assert stock(path) == {}


def test_remove_a_count_only_reduces(path):
    inv.add_item("eggs", 4, db_path=path)
    reply = say(path, "remove 1 egg")
    assert reply["action"] == "use"
    assert stock(path) == {("egg", None): 3}


@pytest.mark.parametrize(
    "message", ["remove milk", "I used all the milk", "I finished the milk"]
)
def test_ambiguous_destructive_requests_ask(path, message):
    inv.add_item("milk", 1, "carton", db_path=path)
    inv.add_item("milk", 2, db_path=path)
    reply = say(path, message)
    assert not reply["changed"]
    assert "more than one way" in reply["reply"]
    assert len(stock(path)) == 2


def test_counted_use_prefers_row_without_unit(path):
    inv.add_item("milk", 1, "carton", db_path=path)
    inv.add_item("milk", 2, db_path=path)
    say(path, "used 1 milk")
    assert stock(path) == {("milk", "carton"): 1, ("milk", None): 1}


@pytest.mark.parametrize(
    "message",
    [
        "I didn't use any milk",
        "don't remove the milk",
        "did I use milk",
        "got milk?",
        "I used some milk",
        "I used milk",
        "I used the milk",
        "add some milk",
        "add more milk",
        "add 0 milk",
        "add -2 milk",
        "add 1/0 milk",
        "add 999999999 milk",
        "add milk 2",
        "add milk and eggs",
        "add milk, eggs",
        "add",
        "add 2",
        "add 2 cartons",
        "remove it",
        "remove everything",
        "delete all items",
        "I used all",
        "throw milk",
        "add !!!",
        "drop table inventory",
        "I got home",
        "got it",
        "buy milk",
        "added 2 milk by mistake",
        "use milk tomorrow",
        "used all but 1 milk",
        "I will use 1 milk",
        "asdfghjkl",
        "!!!",
        "x" * 1000,
    ],
)
def test_unsafe_or_unclear_messages_change_nothing(path, message):
    inv.add_item("milk", 2, db_path=path)
    reply = say(path, message)
    assert not reply["changed"]
    assert reply["reply"]
    assert stock(path) == {("milk", None): 2}


@pytest.mark.parametrize("message", ["", "   ", None, 42])
def test_empty_or_non_text(path, message):
    assert say(path, message)["action"] == "unknown"


def test_database_failure_is_reported(tmp_path):
    reply = chat.handle_message("list", db_path=tmp_path / "missing" / "x.db")
    assert not reply["changed"]
    assert "couldn't reach" in reply["reply"]


def test_runs_without_streamlit():
    # A fresh interpreter, because other tests import Streamlit.
    code = "import sys, chat_assistant; sys.exit('streamlit' in sys.modules)"
    root = Path(chat.__file__).parent
    assert subprocess.run([sys.executable, "-c", code], cwd=root).returncode == 0


def test_amounts_are_shown_with_at_most_two_decimals(path):
    say(path, "add 1.5 gallon of juice")
    reply = say(path, "I drank 500 ml of juice")
    assert "0.13 gallon" in reply["reply"]
    assert "1.37 gallons left" in reply["reply"]
    assert "1.367914" not in reply["reply"]
    # Stored amounts keep full precision
    assert inv.get_item("juice", db_path=path)["quantity"] == pytest.approx(1.367914)


def test_tiny_amounts_are_not_shown_as_zero():
    assert chat._number_text(0.004) == "0.004"
    assert chat._number_text(3.0) == "3"
    assert chat._number_text(1.5) == "1.5"
