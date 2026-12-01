"""Grocery inventory operations. The only module that reads or writes inventory data."""

import math
import numbers
from datetime import date, datetime, timedelta, timezone

import db

SOURCES = ("receipt", "chat", "manual")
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


def _number(value, allow_negative=False):
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ValueError("Quantity must be a number.")
    value = float(value)
    if not math.isfinite(value):
        raise ValueError("Quantity must be a finite number.")
    if value < 0 and not allow_negative:
        raise ValueError("Quantity must not be negative.")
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


def _to_dict(row):
    item = dict(row)
    item["unit"] = item["unit"] or None
    return item


def _by_id(connection, item_id):
    row = connection.execute("SELECT * FROM inventory WHERE id = ?", (item_id,)).fetchone()
    return _to_dict(row)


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
        raise AmbiguousItemError(key, [_to_dict(row) for row in rows])
    return _to_dict(rows[0]) if rows else None


def _prepare(name, quantity, unit, source, expires_on=None):
    """Validate and normalize the values for one addition."""
    key = normalize_name(name)
    if source not in SOURCES:
        raise ValueError("Source must be one of: {}.".format(", ".join(SOURCES)))
    display_name = " ".join(name.strip(_TRIM).split())
    return (
        key, display_name, _number(quantity), normalize_unit(unit), source, _date(expires_on)
    )


def _add(connection, key, display_name, quantity, unit, source, expires_on):
    row = connection.execute(
        "SELECT id, quantity, expires_on FROM inventory WHERE name = ? AND unit = ?", (key, unit)
    ).fetchone()
    if row is None:
        # A number typed as a unit would read as "2 2s". Checked only for new rows, so
        # rows saved before this rule can still be changed.
        if unit and not any(character.isalpha() for character in unit):
            raise ValueError("Unit must be a word such as 'pack' or 'lb', or left blank.")
        cursor = connection.execute(
            "INSERT INTO inventory "
            "(name, display_name, quantity, unit, source, updated_at, expires_on) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (key, display_name, _round(quantity), unit, source, _now(), expires_on),
        )
        return _by_id(connection, cursor.lastrowid)
    total = _number(_round(row["quantity"] + quantity))
    # Keep the earliest date while older stock remains, so reminders are not late.
    dates = [expires_on, row["expires_on"] if row["quantity"] > 0 else None]
    expiry = min((d for d in dates if d), default=None) if total > 0 else None
    connection.execute(
        "UPDATE inventory SET quantity = ?, source = ?, updated_at = ?, expires_on = ? "
        "WHERE id = ?",
        (total, source, _now(), expiry, row["id"]),
    )
    return _by_id(connection, row["id"])


def add_item(name, quantity=1, unit=None, source="manual", db_path=None, expires_on=None):
    """Add a quantity of an item, merging with a row of the same name and unit."""
    values = _prepare(name, quantity, unit, source, expires_on)
    with db.connect(db_path) as connection:
        return _add(connection, *values)


def add_many(items, source="receipt", db_path=None):
    """Add several item dictionaries. Either all are saved or none are."""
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
    with db.connect(db_path) as connection:
        return [_add(connection, *values) for values in prepared]


def update_quantity(name, delta=None, set_to=None, unit=None, db_path=None):
    """Change an item's quantity by delta, or set it to set_to."""
    if (delta is None) == (set_to is None):
        raise ValueError("Provide exactly one of delta or set_to.")
    if delta is not None:
        delta = _number(delta, allow_negative=True)
    else:
        set_to = _number(set_to)
    with db.connect(db_path) as connection:
        row = _find(connection, name, unit)
        if row is None:
            raise ItemNotFoundError(normalize_name(name))
        new_quantity = _round(set_to if delta is None else row["quantity"] + delta)
        if new_quantity < 0:
            raise InsufficientQuantityError(row, -delta)
        # Nothing is left to expire once the quantity reaches zero.
        expiry = row["expires_on"] if new_quantity > 0 else None
        connection.execute(
            "UPDATE inventory SET quantity = ?, updated_at = ?, expires_on = ? WHERE id = ?",
            (_number(new_quantity), _now(), expiry, row["id"]),
        )
        return _by_id(connection, row["id"])


def set_expiry(name, expires_on, unit=None, db_path=None):
    """Set an item's expiry date, or clear it with None."""
    expiry = _date(expires_on)
    with db.connect(db_path) as connection:
        row = _find(connection, name, unit)
        if row is None:
            raise ItemNotFoundError(normalize_name(name))
        connection.execute(
            "UPDATE inventory SET expires_on = ?, updated_at = ? WHERE id = ?",
            (expiry, _now(), row["id"]),
        )
        return _by_id(connection, row["id"])


def expiring_items(within_days=3, today=None, db_path=None):
    """Return in-stock rows that have expired or expire within the given days."""
    last = ((today or date.today()) + timedelta(days=within_days)).isoformat()
    with db.connect(db_path) as connection:
        rows = connection.execute(
            "SELECT * FROM inventory WHERE quantity > 0 AND expires_on <= ? "
            "ORDER BY expires_on, name",
            (last,),
        ).fetchall()
    return [_to_dict(row) for row in rows]


def remove_item(name, unit=None, db_path=None):
    """Delete an item's row. Return False if there was nothing to delete."""
    with db.connect(db_path) as connection:
        row = _find(connection, name, unit)
        if row is None:
            return False
        connection.execute("DELETE FROM inventory WHERE id = ?", (row["id"],))
        return True


def get_item(name, unit=None, db_path=None):
    """Return the matching row, or None."""
    with db.connect(db_path) as connection:
        return _find(connection, name, unit)


def list_items(db_path=None):
    """Return all rows ordered by name and unit."""
    with db.connect(db_path) as connection:
        rows = connection.execute("SELECT * FROM inventory ORDER BY name, unit").fetchall()
    return [_to_dict(row) for row in rows]
