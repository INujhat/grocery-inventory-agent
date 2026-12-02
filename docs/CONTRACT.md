# Shared module contract

**Status: In use.** The modules below are implemented and tested. It changes only through a
pull request that everyone approves.

## Architecture

```
receipt image -> UI -> receipt_service -> [ReceiptItem] -> review table
              -> save_reviewed_items -> inventory -> db -> inventory.db
chat UI       -> chat_assistant.handle_message -> inventory
inventory UI  -> inventory
```

- Only `inventory.py` reads or writes inventory data. UI and chat code never write SQL.
- `db.py` owns the schema, the connection and the single default database path.
- The chat assistant never imports the parser or the UI.
- The UI never imports the OCR library; it calls `receipt_service`.
- Tests use a temporary database path.

## Data formats

All are plain dictionaries.

### ReceiptItem

| Field | Type | Notes |
|---|---|---|
| `name` | str | Required |
| `quantity` | number | Defaults to 1 |
| `unit` | str or None | |
| `raw_text` | str | Original receipt line |
| `confidence` | number or None | |
| `expires_on` | date, str or None | Optional, entered during review |

### Inventory row

| Field | Type | Notes |
|---|---|---|
| `id` | int | |
| `name` | str | Normalized, used for matching |
| `display_name` | str | As first entered, used for display |
| `quantity` | float | Zero or more |
| `unit` | str or None | Normalized, for example `carton` |
| `source` | str | `receipt`, `chat` or `manual`; set by the latest addition |
| `updated_at` | str | ISO 8601, UTC |
| `expires_on` | str or None | Earliest expiry date among its purchases, `YYYY-MM-DD` |
| `batches` | list | One `{id, quantity, expires_on}` per purchase, in the order they are used |

### ChatReply

| Field | Type | Notes |
|---|---|---|
| `reply` | str | Text shown to the user |
| `action` | str | `query`, `add`, `use`, `set`, `list`, `remove`, `expiry`, `undo`, `help` or `unknown` |
| `changed` | bool | True if the inventory changed; refresh the UI |
| `pending` | dict | Only present when a question is waiting (which item, how much, which purchase, or yes/no). Pass it back unchanged with the next message |

## Functions

Every function accepts an optional `db_path`; `None` means `db.DEFAULT_DB_PATH`.

```python
# db.py
init_db(db_path=DEFAULT_DB_PATH)   # idempotent
connect(db_path=None)              # context manager, used by inventory.py

# inventory.py
add_item(name, quantity=1, unit=None, source="manual", db_path=None, expires_on=None)  # -> row
set_expiry(name, expires_on, unit=None, db_path=None, which="all")      # -> row
set_batch_expiry(batch_id, expires_on, db_path=None)                     # -> row
edit_item(name, quantity=None, dates=None, unit=None, db_path=None, new_name=None)  # -> row
expiring_items(within_days=3, today=None, db_path=None)                  # -> [row + "due"]
remove_expired(today=None, db_path=None)                                 # -> [display_name]
apply_changes(changes, db_path=None)                                     # all or nothing
undo_last(db_path=None)                                                  # -> description or None
receipt_saved_at(fingerprint, db_path=None)                              # -> time or None
add_many(items, source="receipt", db_path=None, receipt=None)            # -> [row]
update_quantity(name, delta=None, set_to=None, unit=None, db_path=None)  # -> row
remove_item(name, unit=None, db_path=None)                               # -> bool
get_item(name, unit=None, db_path=None)                                  # -> row or None
list_items(db_path=None)                                                 # -> [row]
normalize_name(name)                                                     # -> str

# receipt_service.py
scan_receipt(uploaded_file)                    # -> [ReceiptItem]; raises ValueError for unreadable images
receipt_fingerprint(items)                     # -> str, identifies a scanned receipt
save_reviewed_items(items, db_path=None, fingerprint=None)  # calls add_many

# chat_assistant.py
handle_message(message, db_path=None, pending=None)  # -> ChatReply
```

## Behaviour

1. Items merge when normalized name **and** normalized unit match. Names ignore case,
   extra spaces and simple plurals: `Eggs` and `egg` are one item. Exception: an addition with
   `source="receipt"` and no unit joins the item of that name when it has exactly one unit.
2. `unit=None` means "no unit" when adding. When looking up, updating or removing, it means
   "unspecified"; pass `unit=""` to select the item without a unit.
3. If an unspecified unit matches more than one row, `AmbiguousItemError` is raised.
4. `update_quantity` needs exactly one of `delta` or `set_to`. A missing item raises
   `ItemNotFoundError`.
5. Using more than is owned raises `InsufficientQuantityError` and changes nothing.
6. A quantity of zero keeps the row, so the assistant can say you are out.
7. Empty names, and negative, non-finite or non-numeric quantities, raise `ValueError`.
   So do names longer than `MAX_NAME_LENGTH` (60), quantities above `MAX_QUANTITY` (100000),
   and adding a new unit that contains no letter, such as `2`.
8. `add_many` is all or nothing. In each item, `quantity` of `None` means 1, a `source` key
   overrides the argument, and unknown keys are ignored.

9. Each addition is a separate purchase with its own expiry date. Using an item takes from
   the purchase expiring soonest, with undated purchases last.
10. Older databases are upgraded automatically.
11. The last 20 changes can be undone, newest first. `undo_last` raises `UndoError` if the
    inventory was changed in another way since.

All inventory errors subclass `inventory.InventoryError`.
