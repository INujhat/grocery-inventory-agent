import pytest

import inventory as inv


@pytest.fixture
def path(tmp_path):
    return tmp_path / "test.db"


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("  Eggs ", "egg"),
        ("egg", "egg"),
        ("Whole   MILK", "whole milk"),
        ("Tomatoes", "tomato"),
        ("strawberries", "strawberry"),
        ("cookies", "cookie"),
        ("peaches", "peach"),
        ("loaves", "loaf"),
        ("olives", "olive"),
        ("hummus", "hummus"),
        ("asparagus", "asparagus"),
        ("molasses", "molasses"),
        ("swiss", "swiss"),
        ("peas", "pea"),
        ("milk.", "milk"),
    ],
)
def test_normalize_name(raw, expected):
    assert inv.normalize_name(raw) == expected
    assert inv.normalize_name(expected) == expected


@pytest.mark.parametrize("bad", ["", "   ", "?!", None, 3])
def test_normalize_name_rejects_bad_input(bad):
    with pytest.raises(ValueError):
        inv.normalize_name(bad)


@pytest.mark.parametrize(
    "raw, expected",
    [(None, ""), (" ", ""), ("Cartons", "carton"), ("boxes", "box"), ("lbs", "lb"),
     ("pounds", "lb"), ("oz.", "oz"), ("Ounces", "oz"), ("L", "liter")],
)
def test_normalize_unit(raw, expected):
    assert inv.normalize_unit(raw) == expected


def test_add_returns_contract_row(path):
    row = inv.add_item("  Eggs ", 12, db_path=path)
    assert set(row) == {
        "id", "name", "display_name", "quantity", "unit", "source", "updated_at",
        "expires_on", "batches",
    }
    assert (row["name"], row["display_name"], row["quantity"]) == ("egg", "Eggs", 12)
    assert row["unit"] is None
    assert row["source"] == "manual"


def test_spelling_variants_merge(path):
    inv.add_item("Eggs", 2, db_path=path)
    row = inv.add_item("egg", 3, source="chat", db_path=path)
    assert (row["quantity"], row["display_name"], row["source"]) == (5, "Eggs", "chat")
    assert len(inv.list_items(path)) == 1


def test_different_units_stay_separate_and_are_ambiguous(path):
    inv.add_item("milk", 1, "cartons", db_path=path)
    inv.add_item("milk", 2, db_path=path)
    for call in (
        lambda: inv.get_item("milk", db_path=path),
        lambda: inv.update_quantity("milk", delta=-1, db_path=path),
        lambda: inv.remove_item("milk", db_path=path),
    ):
        with pytest.raises(inv.AmbiguousItemError) as error:
            call()
        assert len(error.value.rows) == 2
    assert inv.get_item("milk", "carton", db_path=path)["quantity"] == 1
    assert inv.get_item("milk", "", db_path=path)["quantity"] == 2
    assert len(inv.list_items(path)) == 2


def test_get_and_remove_missing_item(path):
    assert inv.get_item("milk", db_path=path) is None
    assert inv.remove_item("milk", db_path=path) is False


def test_remove(path):
    inv.add_item("milk", db_path=path)
    assert inv.remove_item("Milk", db_path=path) is True
    assert inv.list_items(path) == []


def test_update_by_delta_and_set_to(path):
    inv.add_item("milk", 3, db_path=path)
    assert inv.update_quantity("milk", delta=-1, db_path=path)["quantity"] == 2
    assert inv.update_quantity("milk", set_to=7, db_path=path)["quantity"] == 7


def test_zero_keeps_the_row(path):
    inv.add_item("milk", 1, db_path=path)
    inv.update_quantity("milk", delta=-1, db_path=path)
    assert inv.get_item("milk", db_path=path)["quantity"] == 0


def test_overuse_changes_nothing(path):
    inv.add_item("milk", 1, db_path=path)
    with pytest.raises(inv.InsufficientQuantityError) as error:
        inv.update_quantity("milk", delta=-2, db_path=path)
    assert error.value.row["quantity"] == 1
    assert inv.get_item("milk", db_path=path)["quantity"] == 1


def test_fractions_do_not_accumulate_noise(path):
    inv.add_item("rice", 0.1, db_path=path)
    inv.add_item("rice", 0.2, db_path=path)
    assert inv.update_quantity("rice", delta=-0.3, db_path=path)["quantity"] == 0


def test_update_missing_item(path):
    with pytest.raises(inv.ItemNotFoundError):
        inv.update_quantity("milk", delta=1, db_path=path)


@pytest.mark.parametrize("kwargs", [{}, {"delta": 1, "set_to": 1}, {"set_to": -1},
                                    {"delta": float("nan")}])
def test_update_rejects_bad_arguments(path, kwargs):
    inv.add_item("milk", db_path=path)
    with pytest.raises(ValueError):
        inv.update_quantity("milk", db_path=path, **kwargs)


@pytest.mark.parametrize("quantity", [-1, float("inf"), float("nan"), "2", True, None])
def test_add_rejects_bad_quantity(path, quantity):
    with pytest.raises(ValueError):
        inv.add_item("milk", quantity, db_path=path)
    assert inv.list_items(path) == []


@pytest.mark.parametrize("unit", ["2", "1.5", "#"])
def test_unit_without_letters_is_rejected(path, unit):
    with pytest.raises(ValueError):
        inv.add_many([{"name": "rice"}, {"name": "milk", "unit": unit}], db_path=path)
    assert inv.list_items(path) == []


def test_old_numeric_unit_rows_can_still_be_changed(path):
    with inv.db.connect(path) as connection:
        connection.execute(
            "INSERT INTO inventory (name, display_name, quantity, unit, source, updated_at) "
            "VALUES ('milk', 'Milk', 2, '2', 'receipt', 't')"
        )
    assert inv.add_item("milk", 1, "2", db_path=path)["quantity"] == 3
    assert inv.update_quantity("milk", delta=-1, db_path=path)["quantity"] == 2
    assert inv.remove_item("milk", unit="2", db_path=path)


def test_add_rejects_unknown_source(path):
    with pytest.raises(ValueError):
        inv.add_item("milk", source="email", db_path=path)


def test_overflowing_total_is_rejected(path):
    inv.add_item("milk", 60000, db_path=path)
    with pytest.raises(ValueError):
        inv.add_item("milk", 60000, db_path=path)
    assert inv.get_item("milk", db_path=path)["quantity"] == 60000


def test_quantity_and_name_limits(path):
    with pytest.raises(ValueError):
        inv.add_item("milk", inv.MAX_QUANTITY + 1, db_path=path)
    with pytest.raises(ValueError):
        inv.add_item("a" * (inv.MAX_NAME_LENGTH + 1), 1, db_path=path)
    inv.add_item("a" * inv.MAX_NAME_LENGTH, inv.MAX_QUANTITY, db_path=path)
    inv.add_item("milk", 1, db_path=path)
    with pytest.raises(ValueError):
        inv.edit_item("milk", new_name="b" * (inv.MAX_NAME_LENGTH + 1), db_path=path)
    assert inv.get_item("milk", db_path=path)["quantity"] == 1


def test_add_many_merges_defaults_and_ignores_extra_keys(path):
    rows = inv.add_many(
        [
            {"name": "Anchovies", "quantity": None, "raw_text": "ANCH", "confidence": 0.9},
            {"name": "anchovy", "quantity": 2},
            {"name": "bread", "source": "manual"},
        ],
        db_path=path,
    )
    assert [row["quantity"] for row in rows] == [1, 3, 1]
    assert inv.get_item("anchovy", db_path=path)["source"] == "receipt"
    assert inv.get_item("bread", db_path=path)["source"] == "manual"


@pytest.mark.parametrize("bad", [{"name": ""}, {"quantity": 1}, {"name": "x", "quantity": -1},
                                 "milk"])
def test_add_many_is_all_or_nothing(path, bad):
    with pytest.raises(ValueError):
        inv.add_many([{"name": "milk"}, bad], db_path=path)
    assert inv.list_items(path) == []


def test_add_many_rolls_back_database_errors(path):
    with pytest.raises(ValueError):
        inv.add_many(
            [{"name": "rice"}, {"name": "milk", "quantity": 1e308},
             {"name": "milk", "quantity": 1e308}],
            db_path=path,
        )
    assert inv.list_items(path) == []


def test_data_persists_in_default_database(path, monkeypatch):
    monkeypatch.setattr(inv.db, "DEFAULT_DB_PATH", path)
    inv.add_item("milk")
    assert path.exists()
    assert inv.get_item("milk")["quantity"] == 1


def test_names_are_not_interpreted_as_sql(path):
    name = "x'; DROP TABLE inventory; --"
    inv.add_item(name, db_path=path)
    assert inv.get_item(name, db_path=path) is not None


def test_receipt_line_without_unit_joins_the_item_that_has_one(path):
    inv.add_item("milk", 2, "carton", db_path=path)
    inv.add_many([{"name": "MILK", "quantity": 1}], db_path=path)
    rows = inv.list_items(path)
    assert [(r["name"], r["unit"], r["quantity"]) for r in rows] == [("milk", "carton", 3)]
    assert inv.undo_last(db_path=path)
    assert [r["quantity"] for r in inv.list_items(path)] == [2]


def test_receipt_line_stays_separate_when_it_could_join_two_items(path):
    inv.add_item("milk", 1, "carton", db_path=path)
    inv.add_item("milk", 1, "gallon", db_path=path)
    inv.add_many([{"name": "milk", "quantity": 1}], db_path=path)
    assert len(inv.list_items(path)) == 3


def test_manual_and_chat_additions_without_unit_stay_separate(path):
    inv.add_item("milk", 2, "carton", db_path=path)
    inv.add_item("milk", 1, db_path=path)
    inv.add_item("milk", 1, source="chat", db_path=path)
    by_unit = {r["unit"]: r["quantity"] for r in inv.list_items(path)}
    assert by_unit == {"carton": 2, None: 2}
