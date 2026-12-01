# Grocery Inventory Agent

A CS415 (Human-Computer Interaction) group project: scan a grocery receipt, correct the
detected items, keep a persistent inventory and ask a chat assistant about it.

**Status:** working prototype. Receipt scanning has not yet been verified on real receipts.

## Modules

| File | Purpose |
|---|---|
| `app.py`, `ui/` | Streamlit interface: chat and receipt review |
| `receipt_service.py`, `parser.py` | Receipt OCR and saving reviewed items |
| `chat_assistant.py` | Rule-based chat over the inventory |
| `inventory.py` | Add, update, remove and list items |
| `db.py` | SQLite schema and connection |
| `evaluate.py` | Parser accuracy against transcribed receipts |
| `prototype_demo.py` | Earlier demo, superseded by `app.py` |

## Setup

Requires Python 3.9 or newer. Scanning also needs the Tesseract program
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

## Edit the inventory

Open **Edit inventory** to change quantities and dates, add or remove items, or undo the
last change. The app is reachable only from this computer.

Saving a receipt that was saved before shows a warning. This compares the scanned lines,
so a new photo that reads differently is not recognised.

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
