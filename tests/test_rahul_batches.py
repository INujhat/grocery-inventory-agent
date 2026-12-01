from datetime import date, timedelta

import pytest

import chat_assistant as chat
import db
import inventory as inv

TODAY = date(2026, 12, 1)


@pytest.fixture
def path(tmp_path):
    return tmp_path / "batches.db"


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    monkeypatch.setattr(chat, "_today", lambda: TODAY)


def day(offset):
    return (TODAY + timedelta(days=offset)).isoformat()


def talk(path, *messages):
    pending = None
    for message in messages:
        reply = chat.handle_message(message, db_path=path, pending=pending)
        pending = reply.get("pending")
    return reply


def batches(path, name="yogurt"):
    return [(b["quantity"], b["expires_on"]) for b in inv.get_item(name, db_path=path)["batches"]]


def stock(path):
    return {r["name"]: r["quantity"] for r in inv.list_items(path)}


def two_purchases(path):
    inv.add_item("yogurt", 0.5, db_path=path, expires_on=day(1))
    inv.add_item("yogurt", 1, db_path=path)


# --- purchases -------------------------------------------------------------

def test_each_purchase_keeps_its_date(path):
    two_purchases(path)
    inv.set_expiry("yogurt", day(7), db_path=path, which="latest")
    assert batches(path) == [(0.5, day(1)), (1, day(7))]
    assert inv.get_item("yogurt", db_path=path)["expires_on"] == day(1)


def test_soonest_is_used_first(path):
    two_purchases(path)
    inv.set_expiry("yogurt", day(7), db_path=path, which="latest")
    inv.update_quantity("yogurt", delta=-0.75, db_path=path)
    assert batches(path) == [(0.75, day(7))]
    assert inv.get_item("yogurt", db_path=path)["expires_on"] == day(7)


def test_only_the_due_part_is_reported(path):
    two_purchases(path)
    inv.set_expiry("yogurt", day(30), db_path=path, which="latest")
    [row] = inv.expiring_items(3, today=TODAY, db_path=path)
    assert (row["quantity"], row["due"]) == (1.5, 0.5)


@pytest.mark.parametrize("message", [
    "The second yogurt I bought has expiry date 7 days later",
    "the new yogurt expires in 7 days",
    "new yogurt expires 7 days from now",
])
def test_dating_the_new_purchase_in_chat(path, message):
    two_purchases(path)
    assert talk(path, message)["changed"]
    assert batches(path) == [(0.5, day(1)), (1, day(7))]


@pytest.mark.parametrize("answer, expected", [
    ("new", [(0.5, day(1)), (1, day(7))]),
    ("old", [(1, None), (0.5, day(7))]),
    ("all", [(0.5, day(7)), (1, day(7))]),
])
def test_chat_asks_which_purchase(path, answer, expected):
    two_purchases(path)
    asked = talk(path, "yogurt expires in 7 days")
    assert not asked["changed"] and "Which" in asked["reply"]
    talk(path, "yogurt expires in 7 days", answer)
    assert sorted(batches(path), key=str) == sorted(expected, key=str)


def test_database_without_batches_is_upgraded(path):
    inv.add_item("yogurt", 2, db_path=path, expires_on=day(5))
    with db.connect(path) as connection:
        connection.execute("DELETE FROM batches")
    assert batches(path) == [(2, day(5))]


@pytest.mark.parametrize("quantity", [5, 1])
def test_changes_by_an_older_version_are_repaired(path, quantity):
    inv.add_item("yogurt", 2, db_path=path, expires_on=day(5))
    with db.connect(path) as connection:
        connection.execute("UPDATE inventory SET quantity = ?", (quantity,))
    assert sum(q for q, _ in batches(path)) == quantity


def test_remove_expired_keeps_fresh_stock(path):
    inv.add_item("yogurt", 1, db_path=path, expires_on=day(-1))
    inv.add_item("yogurt", 2, db_path=path, expires_on=day(4))
    asked = talk(path, "throw away expired food")
    assert not asked["changed"] and stock(path) == {"yogurt": 3}
    talk(path, "throw away expired food", "yes")
    assert batches(path) == [(2, day(4))]


# --- undo ------------------------------------------------------------------

@pytest.mark.parametrize("change", [
    lambda p: inv.add_item("milk", 3, db_path=p),
    lambda p: inv.add_item("yogurt", 3, db_path=p),
    lambda p: inv.update_quantity("yogurt", delta=-1, db_path=p),
    lambda p: inv.remove_item("yogurt", db_path=p),
    lambda p: inv.set_expiry("yogurt", day(9), db_path=p),
    lambda p: inv.add_many([{"name": "milk"}, {"name": "yogurt"}], db_path=p, receipt="r"),
    lambda p: inv.remove_expired(today=TODAY + timedelta(days=5), db_path=p),
])
def test_undo_restores_the_previous_state(path, change):
    two_purchases(path)
    before = inv.list_items(path)
    change(path)
    assert inv.list_items(path) != before
    assert inv.undo_last(path)
    assert inv.list_items(path) == before
    assert inv.receipt_saved_at("r", path) is None


def test_undo_steps_back_one_change_at_a_time(path):
    inv.add_item("milk", db_path=path)
    inv.add_item("milk", db_path=path)
    inv.undo_last(path)
    assert stock(path) == {"milk": 1}
    inv.undo_last(path)
    assert stock(path) == {}
    assert inv.undo_last(path) is None


def test_undo_refuses_after_an_outside_change(path):
    inv.add_item("milk", db_path=path)
    with db.connect(path) as connection:
        connection.execute("UPDATE inventory SET quantity = 9")
    with pytest.raises(inv.UndoError):
        inv.undo_last(path)
    assert "can't undo" in talk(path, "undo")["reply"]


def test_undo_in_chat(path):
    inv.add_item("milk", 2, db_path=path)
    talk(path, "remove milk")
    assert talk(path, "undo")["changed"]
    assert stock(path) == {"milk": 2}
    for message in ("oops that was wrong", "undo?"):
        assert not talk(path, message)["changed"]
    assert stock(path) == {"milk": 2}


def test_failed_change_adds_no_history(path):
    inv.add_item("milk", db_path=path)
    with pytest.raises(inv.InsufficientQuantityError):
        inv.update_quantity("milk", delta=-5, db_path=path)
    inv.undo_last(path)
    assert stock(path) == {}


# --- corrections, amounts, units, several items ------------------------------

@pytest.mark.parametrize("message, left", [
    ("set eggs to 6", 6), ("change eggs to 3", 3), ("update the eggs quantity to 4", 4),
    ("I have 6 eggs", 6), ("there are 2 eggs left", 2), ("only 5 eggs left", 5),
    ("set eggs to zero", 0), ("I have no eggs", 0),
])
def test_correcting_a_quantity(path, message, left):
    inv.add_item("eggs", 12, db_path=path)
    assert talk(path, message)["changed"]
    assert stock(path) == {"egg": left}


@pytest.mark.parametrize("message", [
    "do I have 6 eggs?", "I have 6 eggs?", "set eggs to lots", "set bread to 2",
    "I don't have 6 eggs", "set eggs to -1",
])
def test_corrections_that_must_not_change_anything(path, message):
    inv.add_item("eggs", 12, db_path=path)
    assert not talk(path, message)["changed"]
    assert stock(path) == {"egg": 12}


@pytest.mark.parametrize("answer, left", [
    ("2", 2), ("half", 2), ("all", 0), ("I used 1", 3), ("1 egg", 3), ("a quarter of it", 3),
])
def test_answering_how_much(path, answer, left):
    inv.add_item("eggs", 4, db_path=path)
    assert "How much" in talk(path, "I used some eggs")["reply"]
    assert talk(path, "I used some eggs", answer)["changed"]
    assert stock(path) == {"egg": left}


@pytest.mark.parametrize("answer", ["no", "banana", "9", "2 bananas"])
def test_bad_amount_answers_change_nothing(path, answer):
    inv.add_item("eggs", 4, db_path=path)
    assert not talk(path, "I used some eggs", answer)["changed"]
    assert stock(path) == {"egg": 4}


@pytest.mark.parametrize("message, left", [
    ("used 200g of rice", 0.8), ("used 200 grams of rice", 0.8), ("used 1 lb of rice", 0.546408),
    ("set rice to 500g", 0.5), ("add 500g rice", 1.5),
])
def test_weight_units_are_converted(path, message, left):
    inv.add_item("rice", 1, "kg", db_path=path)
    assert talk(path, message)["changed"]
    assert stock(path) == {"rice": pytest.approx(left)}


def test_unrelated_units_are_not_converted(path):
    inv.add_item("rice", 1, "kg", db_path=path)
    assert not talk(path, "used 1 cup of rice")["changed"]


@pytest.mark.parametrize("message, expected", [
    ("add milk, eggs and bread", {"milk": 3, "egg": 5, "bread": 1}),
    ("add 2 milk and 3 eggs", {"milk": 4, "egg": 7}),
    ("I finished the milk and the eggs", {"milk": 0, "egg": 0}),
    ("I used 1 milk and 2 eggs", {"milk": 1, "egg": 2}),
    ("remove milk and eggs", {}),
])
def test_several_items_are_confirmed_then_applied_together(path, message, expected):
    inv.add_item("milk", 2, db_path=path)
    inv.add_item("eggs", 4, db_path=path)
    start = stock(path)
    asked = talk(path, message)
    assert "Go ahead?" in asked["reply"] and stock(path) == start
    assert talk(path, message, "yes")["changed"]
    assert stock(path) == expected
    talk(path, "undo")
    assert stock(path) == start


@pytest.mark.parametrize("message", [
    "used 1 milk and 9 eggs", "used 1 milk and some eggs", "remove milk and bread",
    "add milk and remove eggs", "used 1 milk and 1 milk",
])
def test_several_items_with_a_problem_change_nothing(path, message):
    inv.add_item("milk", 2, db_path=path)
    inv.add_item("eggs", 4, db_path=path)
    talk(path, message, "yes")
    assert stock(path) == {"milk": 2, "egg": 4}


def test_asking_about_several_items(path):
    inv.add_item("milk", 2, db_path=path)
    reply = talk(path, "do I have milk or eggs?")["reply"]
    assert "milk: 2" in reply and "eggs isn't" in reply


# --- everyday phrases ------------------------------------------------------

@pytest.mark.parametrize("message", [
    "yogurt?", "any yogurt", "show me yogurt", "we're running low on yogurt",
    "is the yogurt still good?", "what should I use first?",
])
def test_everyday_questions(path, message):
    inv.add_item("yogurt", 2, db_path=path, expires_on=day(2))
    reply = talk(path, message)
    assert "yogurt" in reply["reply"] and not reply["changed"]


def test_what_to_buy_and_thanks(path):
    inv.add_item("milk", 0, db_path=path)
    assert "milk" in talk(path, "what do I need to buy?")["reply"]
    assert "welcome" in talk(path, "thanks")["reply"]


def test_edit_item_renames_and_undo_restores(tmp_path):
    path = tmp_path / "rename.db"
    inv.add_item("PAPRIKA 007874225458 F", 1, db_path=path)
    row = inv.edit_item("PAPRIKA 007874225458 F", new_name="Paprika", db_path=path)
    assert (row["name"], row["display_name"]) == ("paprika", "Paprika")
    assert inv.get_item("PAPRIKA 007874225458 F", db_path=path) is None
    inv.undo_last(db_path=path)
    assert inv.get_item("PAPRIKA 007874225458 F", db_path=path)["quantity"] == 1


def test_edit_item_rename_with_quantity_and_merge(tmp_path):
    path = tmp_path / "merge.db"
    inv.add_item("Flour", 2, db_path=path, expires_on="2027-01-01")
    inv.add_item("GV FLOUR 007874200398 F", 1, db_path=path)
    row = inv.edit_item("GV FLOUR 007874200398 F", quantity=3, new_name="flour", db_path=path)
    assert row["quantity"] == 5
    assert sum(b["quantity"] for b in row["batches"]) == 5
    assert len(inv.list_items(db_path=path)) == 1
    with pytest.raises(ValueError):
        inv.edit_item("Flour", new_name="  ", db_path=path)


def test_undo_messages_describe_what_was_done(tmp_path):
    path = tmp_path / "words.db"
    inv.add_item("egg", 2, db_path=path)
    inv.update_quantity("egg", delta=-1, db_path=path)
    assert inv.undo_last(db_path=path) == "using 1 egg"
    inv.update_quantity("egg", delta=3, db_path=path)
    assert inv.undo_last(db_path=path) == "adding 3 egg"
    inv.update_quantity("egg", set_to=7, db_path=path)
    assert inv.undo_last(db_path=path) == "setting egg to 7"
    inv.apply_changes([{"op": "add", "name": "milk", "quantity": 1}], db_path=path)
    assert inv.undo_last(db_path=path) == "changing 1 item"


def test_chat_undo_matches_the_action(tmp_path):
    path = tmp_path / "chat.db"
    chat.handle_message("Add 2 eggs", db_path=path)
    chat.handle_message("Used 1 egg", db_path=path)
    assert "using 1 egg" in chat.handle_message("undo", db_path=path)["reply"].lower()


def test_rename_keeps_units_apart_and_survives_case_change(tmp_path):
    path = tmp_path / "units.db"
    inv.add_item("Milk", 1, unit="gallon", db_path=path)
    inv.add_item("Whole", 2, unit="liter", db_path=path)
    # Same name but a different unit is a different item, so no merge.
    inv.edit_item("Whole", unit="liter", new_name="Milk", db_path=path)
    assert sorted((r["name"], r["unit"], r["quantity"]) for r in inv.list_items(db_path=path)) == [
        ("milk", "gallon", 1), ("milk", "liter", 2)]
    # Fixing only the capital letters is not a merge with itself.
    row = inv.edit_item("Milk", unit="liter", new_name="MILK", db_path=path)
    assert (row["display_name"], row["quantity"]) == ("MILK", 2)


def test_rename_to_same_name_and_unknown_item(tmp_path):
    path = tmp_path / "same.db"
    inv.add_item("Rice", 1, db_path=path)
    assert inv.edit_item("Rice", new_name="Rice", db_path=path)["quantity"] == 1
    with pytest.raises(inv.ItemNotFoundError):
        inv.edit_item("Nothing", new_name="Something", db_path=path)
    with pytest.raises(ValueError):
        inv.edit_item("Rice", new_name=5, db_path=path)
    assert [r["name"] for r in inv.list_items(db_path=path)] == ["rice"]


def test_rename_edit_with_dates_is_one_undo_and_merge_undo_restores_both(tmp_path):
    path = tmp_path / "undo.db"
    inv.add_item("Flour", 2, db_path=path, expires_on="2027-01-01")
    inv.add_item("GV FLOUR 1 F", 1, db_path=path, expires_on="2026-12-05")
    before = sorted((r["name"], r["quantity"], r["expires_on"]) for r in inv.list_items(db_path=path))
    batch = inv.get_item("GV FLOUR 1 F", db_path=path)["batches"][0]["id"]
    row = inv.edit_item("GV FLOUR 1 F", quantity=4, dates={batch: "2026-12-09"},
                        new_name="flour", db_path=path)
    assert row["quantity"] == 6 and row["expires_on"] == "2026-12-09"
    assert inv.undo_last(db_path=path) == "editing gv flour 1 f"
    assert sorted((r["name"], r["quantity"], r["expires_on"]) for r in inv.list_items(db_path=path)) == before
