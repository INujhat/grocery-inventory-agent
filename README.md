# Grocery Inventory Agent

A CS415 (Human-Computer Interaction) group project: scan a grocery receipt, correct the
detected items, keep a persistent inventory and ask a chat assistant about it.

**Status:** working app. Scanning, saving, chat and the My inventory pop-up are in place. Receipt OCR is imperfect, so every scanned item must be checked before saving; final checks on real receipts are tracked in `NUJHAT_FINAL_TESTING.md`.

## Modules

| File | Purpose |
|---|---|
| `app.py`, `ui/` | Streamlit interface: chat, receipt review and the My inventory pop-up |
| `receipt_service.py`, `parser.py` | Receipt OCR and saving reviewed items |
| `chat_assistant.py` | Rule-based chat over the inventory |
| `inventory.py` | Add, update, remove and list items |
| `db.py` | SQLite schema and connection |
| `evaluate.py` | Parser accuracy against transcribed receipts |
| `prototype_demo.py` | Earlier demo, superseded by `app.py` |

## Setup

Requires Python 3.11 or newer (Streamlit 1.67.0, which is pinned so everyone and the demo computer match, needs it). Scanning also needs the Tesseract program
(`brew install tesseract` on macOS, `sudo apt install tesseract-ocr` on Ubuntu).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt -r requirements-scanner.txt
```

## Run the app

```bash
streamlit run app.py
```

Type a request, or attach a JPG or PNG receipt, check the detected items and tap Save.
Tap **Undo** under a change in the chat to reverse it.
Data is stored in `inventory.db` in the project folder, which Git ignores. Remove names,
card digits and loyalty numbers before sharing any receipt image.

## Test

```bash
pytest
```

## Use the chat from Python

```python
from chat_assistant import handle_message

handle_message("Add 2 cartons of milk")
handle_message("I used 1 carton of milk")
print(handle_message("Do I have milk?")["reply"])  # Yes. milk: 1 carton.
```

## My inventory

Tap **My inventory** to see everything you have. Tap the arrow next to an item to rename it,
change how much you have or its expiry dates, or remove it. Setting the amount to 0 removes
the item. **+ Add an item** adds one by hand. Each change shows in the chat with an **Undo**
link. The app is reachable only from this computer.

Saving a receipt that was saved before shows a warning. This compares the scanned lines,
so a new photo that reads differently is not recognised.

Items are matched by name **and** unit, so "milk" with no unit and "milk" in cartons are
two separate lines when you add them by hand or in chat. A receipt line has no unit, so if
that item is already stored with exactly one unit it is added to that item (2 cartons of milk
plus a scanned MILK makes 3 cartons). If the item has several units, the scan stays separate.

Limits: names up to 60 characters, quantities up to 100000.

## Expiry dates

Set a date on the receipt review card, or in chat: "Milk expires Dec 5", "add 2 eggs that
expire in 5 days", "What's expiring soon?". Slash dates are month/day. The app shows a
reminder for items expired or expiring within 3 days. Nothing is sent while it is closed.
Each purchase keeps its own date, and the soonest is used first. Say "the new milk
expires in 7 days" to date the latest purchase.

## Chat limitations

- Chat remembers only its own last question.
- Changes to several items at once ask for confirmation.
- "Undo" reverses recent changes, one at a time.
- Weight and volume units are converted (for example g and kg); others are not.
- "Half the milk" means half of what is in stock; "half a carton" means 0.5 carton.
- English phrasing that matches its rules; anything unclear leaves the inventory unchanged.
- Item names must match, apart from case and simple plurals. Similar names are suggested.

## Documentation

- [Module contract](docs/CONTRACT.md)
- [Contributing](CONTRIBUTING.md)
