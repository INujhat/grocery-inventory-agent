"""Grocery inventory operations. The only module that reads or writes inventory data."""

import json
import math
import numbers
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

import db

SOURCES = ("receipt", "chat", "manual")
UNDO_LIMIT = 20
_TABLES = ("inventory", "batches", "receipts")
_TRIM = " \t\r\n.,;:!?\"'"

# Words that look plural but are not, or whose singular is identical.
_INVARIANT = {"asparagus", "couscous", "hummus", "molasses", "citrus", "swiss", "greens"}
# Plurals that the suffix rules below would get wrong.
_IRREGULAR = {
    "brioches": "brioche",
    "brownies": "brownie",
    "cookies": "cookie",
    "halves": "half",
    "leaves": "leaf",
    "loaves": "loaf",
    "pies": "pie",
    "quiches": "quiche",
    "smoothies": "smoothie",
    "veggies": "veggie",
}
_UNIT_ALIASES = {
    "lbs": "lb",
    "pound": "lb",
    "ounce": "oz",
    "ozs": "oz",
    "kgs": "kg",
    "kilogram": "kg",
    "kilo": "kg",
    "gram": "g",
    "litre": "liter",
    "l": "liter",
    "pkg": "package",
    "pk": "pack",
}


class InventoryError(Exception):
    """Base class for inventory errors."""


class ItemNotFoundError(InventoryError):
    def __init__(self, name):
        super().__init__("No item named '{}' in the inventory.".format(name))
        self.name = name


class AmbiguousItemError(InventoryError):
    def __init__(self, name, rows):
        super().__init__("'{}' is stored in more than one unit.".format(name))
        self.name = name
        self.rows = rows


class InsufficientQuantityError(InventoryError):
    def __init__(self, row, requested):
        super().__init__(
            "Cannot use {} of '{}': only {} available.".format(
                requested, row["name"], row["quantity"]
            )
        )
        self.row = row
        self.requested = requested


class UndoError(InventoryError):
    """The last change can no longer be reversed safely."""


def _singular(word):
    if word in _IRREGULAR:
        return _IRREGULAR[word]
    if word in _INVARIANT or len(word) <= 3 or word.endswith(("ss", "us", "is")):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("oes", "ches", "shes", "xes", "sses", "zzes")):
        return word[:-2]
    if word.endswith("s"):
        return word[:-1]
    return word


def normalize_name(name):
    """Return the matching key for an item name: lowercase, trimmed and singular."""
    if not isinstance(name, str):
        raise ValueError("Item name must be text.")
    words = name.lower().strip(_TRIM).split()
    if not words:
        raise ValueError("Item name must not be empty.")
    words[-1] = _singular(words[-1])
    return " ".join(words)


def normalize_unit(unit):
    """Return the stored form of a unit. None and blank text both become ''."""
    if unit is None:
        return ""
    if not isinstance(unit, str):
        raise ValueError("Unit must be text or None.")
    cleaned = " ".join(unit.lower().replace(".", "").split())
    if not cleaned:
        return ""
    if cleaned in _UNIT_ALIASES:
        return _UNIT_ALIASES[cleaned]
    singular = _singular(cleaned)
    return _UNIT_ALIASES.get(singular, singular)


# Largest quantity and longest name accepted; the chat assistant uses the same limits.
MAX_QUANTITY = 100000
MAX_NAME_LENGTH = 60


def _check_name(display_name):
    if len(display_name) > MAX_NAME_LENGTH:
        raise ValueError("Item name must be at most {} characters.".format(MAX_NAME_LENGTH))


def _number(value, allow_negative=False):
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError("Quantity must be a number.")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("Quantity must be a finite number.")
    if value < 0 and not allow_negative:
        raise ValueError("Quantity must not be negative.")
    if abs(value) > MAX_QUANTITY:
        raise ValueError("Quantity must be at most {}.".format(MAX_QUANTITY))
    return value


def _round(value):
    # Hide binary floating point noise such as 0.1 + 0.2.
    return round(value, 6)


def _date(value):
    """Return an expiry date as YYYY-MM-DD text, or None if there is none."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, str) and len(value) == 10:
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            pass
    raise ValueError("Expiry date must be a date such as 2026-12-31.")


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _batches(connection, item_id):
    """Batches in the order they get used: earliest expiry first, undated last."""
    rows = connection.execute(
        "SELECT id, quantity, expires_on FROM batches WHERE item_id = ? "
        "ORDER BY expires_on IS NULL, expires_on, id",
        (item_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def _to_dict(connection, row):
    item = dict(row)
    item["unit"] = item["unit"] or None
    item["batches"] = _batches(connection, item["id"])
    return item


def _by_id(connection, item_id):
    row = connection.execute("SELECT * FROM inventory WHERE id = ?", (item_id,)).fetchone()
    return _to_dict(connection, row)


def _find(connection, name, unit):
    """Return the single row matching name and unit, or None. unit=None is unspecified."""
    key = normalize_name(name)
    query = "SELECT * FROM inventory WHERE name = ?"
    params = [key]
    if unit is not None:
        query += " AND unit = ?"
        params.append(normalize_unit(unit))
    rows = connection.execute(query + " ORDER BY unit", params).fetchall()
    if len(rows) > 1:
        raise AmbiguousItemError(key, [_to_dict(connection, row) for row in rows])
    return _to_dict(connection, rows[0]) if rows else None


def _require(connection, name, unit):
    row = _find(connection, name, unit)
    if row is None:
        raise ItemNotFoundError(normalize_name(name))
    return row


def _put_batch(connection, item_id, quantity, expires_on, added_at):
    connection.execute(
        "INSERT INTO batches (item_id, quantity, expires_on, added_at) VALUES (?, ?, ?, ?)",
        (item_id, _round(quantity), expires_on, added_at),
    )


def _take(connection, item_id, amount):
    """Remove an amount from an item's batches, soonest expiry first."""
    for batch in _batches(connection, item_id):
        if amount <= 0:
            return
        left = _round(batch["quantity"] - amount)
        if left > 0:
            connection.execute("UPDATE batches SET quantity = ? WHERE id = ?", (left, batch["id"]))
        else:
            connection.execute("DELETE FROM batches WHERE id = ?", (batch["id"],))
        amount = _round(amount - batch["quantity"])


def _refresh(connection, item_id):
    """An item's expiry date is the earliest among its batches."""
    connection.execute(
        "UPDATE inventory SET expires_on = "
        "(SELECT MIN(expires_on) FROM batches WHERE item_id = ?) WHERE id = ?",
        (item_id, item_id),
    )


def _reconcile(connection):
    """Make batches add up to each item's quantity.

    This upgrades databases saved before batches existed, and repairs changes made by
    an older version of the app.
    """
    items = connection.execute(
        "SELECT i.id, i.quantity, i.expires_on, i.updated_at, "
        "COALESCE(SUM(b.quantity), 0) AS held "
        "FROM inventory i LEFT JOIN batches b ON b.item_id = i.id GROUP BY i.id"
    ).fetchall()
    for item in items:
        gap = _round(item["quantity"] - item["held"])
        if gap > 0:
            expires_on = item["expires_on"] if item["held"] == 0 else None
            _put_batch(connection, item["id"], gap, expires_on, item["updated_at"])
        elif gap < 0:
            _take(connection, item["id"], -gap)
        if gap:
            _refresh(connection, item["id"])


@contextmanager
def _transaction(db_path):
    with db.connect(db_path) as connection:
        _reconcile(connection)
        yield connection


def _snapshot(connection):
    tables = {
        table: [
            dict(row)
            for row in connection.execute("SELECT * FROM {} ORDER BY rowid".format(table))
        ]
        for table in _TABLES
    }
    return json.dumps(tables, sort_keys=True)


@contextmanager
def _change(db_path, description):
    """A transaction whose effect can be reversed with undo_last()."""
    with _transaction(db_path) as connection:
        before = _snapshot(connection)
        yield connection
        after = _snapshot(connection)
        if after != before:
            connection.execute(
                "INSERT INTO history (description, before, after) VALUES (?, ?, ?)",
                (description, before, after),
            )
            connection.execute(
                "DELETE FROM history WHERE id NOT IN "
                "(SELECT id FROM history ORDER BY id DESC LIMIT ?)",
                (UNDO_LIMIT,),
            )


def _prepare(name, quantity, unit, source, expires_on=None):
    """Validate and normalize the values for one addition."""
    key = normalize_name(name)
    if source not in SOURCES:
        raise ValueError("Source must be one of: {}.".format(", ".join(SOURCES)))
    display_name = " ".join(name.strip(_TRIM).split())
    _check_name(display_name)
    return (
        key, display_name, _number(quantity), normalize_unit(unit), source, _date(expires_on)
    )


def _add(connection, key, display_name, quantity, unit, source, expires_on):
    row = connection.execute(
        "SELECT id, quantity FROM inventory WHERE name = ? AND unit = ?", (key, unit)
    ).fetchone()
    if row is None and unit == "" and source == "receipt":
        # A receipt line has no unit. If the item is already stored with one unit, add to
        # that item instead of creating a second line (milk with no unit next to milk in cartons).
        with_unit = connection.execute(
            "SELECT id, quantity FROM inventory WHERE name = ? AND unit != ''", (key,)
        ).fetchall()
        if len(with_unit) == 1:
            row = with_unit[0]
    if row is None:
        # A number typed as a unit would read as "2 2s". Checked only for new rows, so
        # rows saved before this rule can still be changed.
        if unit and not any(character.isalpha() for character in unit):
            raise ValueError("Unit must be a word such as 'pack' or 'lb', or left blank.")
        cursor = connection.execute(
            "INSERT INTO inventory (name, display_name, quantity, unit, source, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (key, display_name, _round(quantity), unit, source, _now()),
        )
        item_id = cursor.lastrowid
    else:
        item_id = row["id"]
        total = _number(_round(row["quantity"] + quantity))
        connection.execute(
            "UPDATE inventory SET quantity = ?, source = ?, updated_at = ? WHERE id = ?",
            (total, source, _now(), item_id),
        )
    if _round(quantity) > 0:
        _put_batch(connection, item_id, quantity, expires_on, _now())
    _refresh(connection, item_id)
    return _by_id(connection, item_id)


def _update(connection, name, delta, set_to, unit):
    row = _require(connection, name, unit)
    new_quantity = _round(set_to if delta is None else row["quantity"] + delta)
    if new_quantity < 0:
        raise InsufficientQuantityError(row, -delta)
    difference = _round(new_quantity - row["quantity"])
    connection.execute(
        "UPDATE inventory SET quantity = ?, updated_at = ? WHERE id = ?",
        (_number(new_quantity), _now(), row["id"]),
    )
    if difference > 0:
        _put_batch(connection, row["id"], difference, None, _now())
    elif difference < 0:
        _take(connection, row["id"], -difference)
    _refresh(connection, row["id"])
    return _by_id(connection, row["id"])


def _delete(connection, name, unit):
    row = _find(connection, name, unit)
    if row is None:
        return False
    connection.execute("DELETE FROM batches WHERE item_id = ?", (row["id"],))
    connection.execute("DELETE FROM inventory WHERE id = ?", (row["id"],))
    return True


def add_item(name, quantity=1, unit=None, source="manual", db_path=None, expires_on=None):
    """Add a quantity of an item, merging with a row of the same name and unit."""
    values = _prepare(name, quantity, unit, source, expires_on)
    with _change(db_path, "adding " + values[1]) as connection:
        return _add(connection, *values)


def add_many(items, source="receipt", db_path=None, receipt=None):
    """Add several item dictionaries. Either all are saved or none are.

    receipt is an optional fingerprint, remembered so a repeat can be noticed.
    """
    prepared = []
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Each item must be a dictionary.")
        quantity = item.get("quantity")
        prepared.append(
            _prepare(
                item.get("name"),
                1 if quantity is None else quantity,
                item.get("unit"),
                item.get("source") or source,
                item.get("expires_on"),
            )
        )
    description = "adding {} item{}".format(len(prepared), "" if len(prepared) == 1 else "s")
    with _change(db_path, description) as connection:
        rows = [_add(connection, *values) for values in prepared]
        if receipt and rows:
            connection.execute(
                "INSERT OR REPLACE INTO receipts (fingerprint, saved_at) VALUES (?, ?)",
                (receipt, _now()),
            )
        return rows


def receipt_saved_at(fingerprint, db_path=None):
    """Return when this receipt was last saved, or None."""
    with _transaction(db_path) as connection:
        row = connection.execute(
            "SELECT saved_at FROM receipts WHERE fingerprint = ?", (fingerprint,)
        ).fetchone()
    return row["saved_at"] if row else None


def _check_update(delta, set_to):
    if (delta is None) == (set_to is None):
        raise ValueError("Provide exactly one of delta or set_to.")
    if delta is not None:
        return _number(delta, allow_negative=True), None
    return None, _number(set_to)


def update_quantity(name, delta=None, set_to=None, unit=None, db_path=None):
    """Change an item's quantity by delta, or set it to set_to."""
    delta, set_to = _check_update(delta, set_to)
    key = normalize_name(name)
    if delta is None:
        description = "setting {} to {:g}".format(key, set_to)
    elif delta < 0:
        description = "using {:g} {}".format(-delta, key)
    else:
        description = "adding {:g} {}".format(delta, key)
    with _change(db_path, description) as connection:
        return _update(connection, name, delta, set_to, unit)


def apply_changes(changes, db_path=None):
    """Apply several changes together; one undo reverses them all.

    Each change is a dictionary with "op" ("add", "use" or "remove"), "name", and
    optionally "unit", "quantity" and "expires_on". A use without a quantity uses all.
    """
    with _change(db_path, "changing {} item{}".format(len(changes), "" if len(changes) == 1 else "s")) as connection:
        for change in changes:
            name, unit = change["name"], change.get("unit")
            quantity = change.get("quantity")
            if change["op"] == "add":
                _add(connection, *_prepare(
                    name, quantity, unit, "chat", change.get("expires_on")))
            elif change["op"] == "use":
                delta, set_to = _check_update(
                    None if quantity is None else -quantity, 0 if quantity is None else None)
                _update(connection, name, delta, set_to, unit or "")
            elif change["op"] == "remove":
                if not _delete(connection, name, unit or ""):
                    raise ItemNotFoundError(name)
            else:
                raise ValueError("Unknown change.")


def set_expiry(name, expires_on, unit=None, db_path=None, which="all"):
    """Set or clear (None) the expiry date of all, the "latest" or the "oldest" purchase."""
    expiry = _date(expires_on)
    if which not in ("all", "latest", "oldest"):
        raise ValueError("which must be 'all', 'latest' or 'oldest'.")
    with _change(db_path, "changing the date of " + normalize_name(name)) as connection:
        row = _require(connection, name, unit)
        ids = sorted(batch["id"] for batch in row["batches"])
        if which != "all":
            ids = ids[-1:] if which == "latest" else ids[:1]
        for batch_id in ids:
            connection.execute(
                "UPDATE batches SET expires_on = ? WHERE id = ?", (expiry, batch_id)
            )
        connection.execute(
            "UPDATE inventory SET updated_at = ? WHERE id = ?", (_now(), row["id"])
        )
        _refresh(connection, row["id"])
        return _by_id(connection, row["id"])


def set_batch_expiry(batch_id, expires_on, db_path=None):
    """Set or clear the expiry date of one purchase."""
    expiry = _date(expires_on)
    with _change(db_path, "changing an expiry date") as connection:
        batch = connection.execute(
            "SELECT item_id FROM batches WHERE id = ?", (batch_id,)
        ).fetchone()
        if batch is None:
            raise ItemNotFoundError("that purchase")
        connection.execute("UPDATE batches SET expires_on = ? WHERE id = ?", (expiry, batch_id))
        _refresh(connection, batch["item_id"])
        return _by_id(connection, batch["item_id"])


def _rename(connection, row, new_name):
    """Give an item a new name; merge it into an item that already has that name and unit."""
    key = normalize_name(new_name)
    display_name = " ".join(new_name.strip(_TRIM).split())
    other = connection.execute(
        "SELECT id FROM inventory WHERE name = ? AND unit = ? AND id != ?",
        (key, normalize_unit(row["unit"]), row["id"]),
    ).fetchone()
    if other is None:
        connection.execute(
            "UPDATE inventory SET name = ?, display_name = ?, updated_at = ? WHERE id = ?",
            (key, display_name, _now(), row["id"]),
        )
        return row["id"]
    current = connection.execute(
        "SELECT quantity FROM inventory WHERE id = ?", (row["id"],)
    ).fetchone()["quantity"]
    connection.execute("UPDATE batches SET item_id = ? WHERE item_id = ?", (other["id"], row["id"]))
    connection.execute(
        "UPDATE inventory SET quantity = ROUND(quantity + ?, 6), updated_at = ? WHERE id = ?",
        (current, _now(), other["id"]),
    )
    connection.execute("DELETE FROM inventory WHERE id = ?", (row["id"],))
    return other["id"]


def edit_item(name, quantity=None, dates=None, unit=None, db_path=None, new_name=None):
    """Change a quantity, purchase dates and name together, so one undo reverses all.

    dates maps a batch id to a new expiry date or None. new_name renames the item; if an
    item with that name and unit already exists, the two are merged.
    """
    prepared = {batch_id: _date(value) for batch_id, value in (dates or {}).items()}
    if quantity is not None:
        quantity = _number(quantity)
    if new_name is not None:
        normalize_name(new_name)
        _check_name(" ".join(new_name.strip(_TRIM).split()))
    with _change(db_path, "editing " + normalize_name(name)) as connection:
        row = _require(connection, name, unit)
        for batch_id, expiry in prepared.items():
            connection.execute(
                "UPDATE batches SET expires_on = ? WHERE id = ? AND item_id = ?",
                (expiry, batch_id, row["id"]),
            )
        _refresh(connection, row["id"])
        if quantity is not None:
            _update(connection, name, None, quantity, unit)
        item_id = row["id"]
        if new_name is not None:
            item_id = _rename(connection, row, new_name)
            _refresh(connection, item_id)
        return _by_id(connection, item_id)


def expiring_items(within_days=3, today=None, db_path=None):
    """Return in-stock rows that have expired or expire within the given days.

    Each row also has "due", the quantity that is expired or expiring.
    """
    last = ((today or date.today()) + timedelta(days=within_days)).isoformat()
    with _transaction(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM inventory WHERE quantity > 0 AND expires_on <= ? "
            "ORDER BY expires_on, name",
            (last,),
        ).fetchall()
        items = [_to_dict(connection, row) for row in rows]
    for item in items:
        item["due"] = _round(sum(
            b["quantity"] for b in item["batches"]
            if b["expires_on"] and b["expires_on"] <= last
        ))
    return items


def remove_expired(today=None, db_path=None):
    """Discard purchases dated before today. Return the names affected."""
    day = (today or date.today()).isoformat()
    with _change(db_path, "removing expired food") as connection:
        expired = connection.execute(
            "SELECT b.id, b.quantity, b.item_id, i.display_name FROM batches b "
            "JOIN inventory i ON i.id = b.item_id WHERE b.expires_on < ?",
            (day,),
        ).fetchall()
        for batch in expired:
            connection.execute("DELETE FROM batches WHERE id = ?", (batch["id"],))
            connection.execute(
                "UPDATE inventory SET quantity = MAX(0, ROUND(quantity - ?, 6)), "
                "updated_at = ? WHERE id = ?",
                (batch["quantity"], _now(), batch["item_id"]),
            )
            _refresh(connection, batch["item_id"])
        return sorted({batch["display_name"] for batch in expired})


def undo_last(db_path=None):
    """Reverse the most recent change. Return its description, or None if there is none."""
    with _transaction(db_path) as connection:
        entry = connection.execute("SELECT * FROM history ORDER BY id DESC LIMIT 1").fetchone()
        if entry is None:
            return None
        if _snapshot(connection) != entry["after"]:
            raise UndoError("The inventory changed in another way since then.")
        for table, rows in json.loads(entry["before"]).items():
            if table not in _TABLES:
                raise UndoError("The saved history cannot be read.")
            connection.execute("DELETE FROM {}".format(table))
            for row in rows:
                connection.execute(
                    "INSERT INTO {} ({}) VALUES ({})".format(
                        table, ", ".join(row), ", ".join("?" * len(row))
                    ),
                    list(row.values()),
                )
        connection.execute("DELETE FROM history WHERE id = ?", (entry["id"],))
        return entry["description"]


def remove_item(name, unit=None, db_path=None):
    """Delete an item's row. Return False if there was nothing to delete."""
    with _change(db_path, "removing " + normalize_name(name)) as connection:
        return _delete(connection, name, unit)


def get_item(name, unit=None, db_path=None):
    """Return the matching row, or None."""
    with _transaction(db_path) as connection:
        return _find(connection, name, unit)


def list_items(db_path=None):
    """Return all rows ordered by name and unit."""
    with _transaction(db_path) as connection:
        rows = connection.execute("SELECT * FROM inventory ORDER BY name, unit").fetchall()
        return [_to_dict(connection, row) for row in rows]
