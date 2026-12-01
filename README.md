# Grocery Inventory Agent

A CS415 (Human-Computer Interaction) group project: scan a grocery receipt, correct the
detected items, keep a persistent inventory and ask a chat assistant about it.

**Status:** early development. The receipt scanner prototype has not been imported yet.

## What works now

| Module | Purpose |
|---|---|
| `db.py` | SQLite schema and connection |
| `inventory.py` | Add, update, remove and list items |
| `chat_assistant.py` | Rule-based chat over the inventory |

| `receipt_service.py` | Receipt OCR and saving reviewed items |
| `prototype_demo.py` | Temporary Streamlit demo |

## Run the demo

Scanning needs the Tesseract program (`brew install tesseract` on macOS,
`sudo apt install tesseract-ocr` on Ubuntu).

```bash
pip install -r requirements-scanner.txt
streamlit run prototype_demo.py
```

## Try it

Requires Python 3.9 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-dev.txt -r requirements-scanner.txt
pytest
```

```python
from chat_assistant import handle_message

handle_message("Add 2 cartons of milk")
handle_message("I used 1 carton of milk")
print(handle_message("Do I have milk?")["reply"])  # Yes. milk: 1 carton.
```

This writes to `inventory.db` in the project folder, which Git ignores.

## Chat limitations

- One item per message, with no memory of earlier messages.
- "Half the milk" means half of what is in stock; "half a carton" means 0.5 carton.
- English phrasing that matches its rules; anything unclear leaves the inventory unchanged.
- Item names must match, apart from case and simple plurals. Similar names are suggested.

## Documentation

- [Module contract](docs/CONTRACT.md)
- [Contributing](CONTRIBUTING.md)
