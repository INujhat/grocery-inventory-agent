"""Local shopping list stored separately from existing inventory.db."""
import sqlite3
from pathlib import Path
from store_optimizer import Need

DEFAULT_PATH = Path(__file__).with_name('shopping_ai.db')


def _connect(path=None):
    c = sqlite3.connect(str(path or DEFAULT_PATH))
    c.execute('CREATE TABLE IF NOT EXISTS shopping_items (item TEXT NOT NULL, unit TEXT NOT NULL, quantity REAL NOT NULL, PRIMARY KEY (item, unit))')
    return c


def list_needs(path=None):
    with _connect(path) as c:
        return [Need(row[0], row[2], row[1]) for row in c.execute('SELECT item, unit, quantity FROM shopping_items ORDER BY item, unit')]


def add_need(item, qty, unit, path=None):
    import math
    item = str(item).lower().strip()
    unit = str(unit).lower().strip()
    qty = float(qty)
    if not item or len(item) > 60 or len(unit) > 20 or not (math.isfinite(qty) and 0 < qty <= 10000):
        raise ValueError('Invalid item or quantity')
    with _connect(path) as c:
        c.execute('INSERT INTO shopping_items (item, unit, quantity) VALUES (?, ?, ?) ON CONFLICT(item,unit) DO UPDATE SET quantity = MIN(10000, quantity + excluded.quantity)', (item, unit, qty))


def remove_need(item, unit=None, path=None):
    with _connect(path) as c:
        if unit is None:
            c.execute('DELETE FROM shopping_items WHERE item = ?', (item.lower().strip(),))
        else:
            c.execute('DELETE FROM shopping_items WHERE item = ? AND unit = ?', (item.lower().strip(), unit.lower().strip()))


def clear_needs(path=None):
    with _connect(path) as c:
        c.execute('DELETE FROM shopping_items')
