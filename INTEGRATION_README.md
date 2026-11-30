# Nujhat's scanner integration package

Built from the existing receipt scanner P3 prototype. Includes:

- `parser.py`: existing receipt OCR + filtering and quantity/deduplication rules
- `evaluate.py`: existing evaluation script
- `receipt_service.py`: NEW shared-contract adapter used by UI (Issue #7)
- `test_receipt_service.py`: NEW automated contract tests
- `prototype_demo.py`: OPTIONAL Streamlit UI that connects receipt scan, SQLite inventory, and Rahul's rule-based chat until Yuliana delivers the final interface
- `requirements-scanner.txt`: Scanner runtime dependencies (does not replace Rahul's requirements)

## Installing into the shared GitHub repository

1. Clone Rahul's repo, check out `feature/rahul-chat` **until all five stacked PRs are merged**; after that use `main`.
2. Create `feature/nujhat-scanner` from that branch.
3. Copy these files to repo root: `parser.py`, `evaluate.py`, `receipt_service.py`, `test_receipt_service.py`, `prototype_demo.py`, `requirements-scanner.txt`. Do not overwrite the team's app/UI file.
4. Install `pip install -r requirements-scanner.txt -r requirements-dev.txt`.
5. Run `python -m pytest -q` and `streamlit run prototype_demo.py`.
6. Verify: receipt scan -> edit corrected quantities -> save -> inventory -> chat query -> use an item -> inventory updated.
7. Open a PR titled `feat(scanner): integrate receipt OCR with shared inventory` against `main` once Rahul's PR chain is merged.

No real receipt photos or participant names are included. Do not commit `.venv/`, receipts containing personal details, `inventory.db`, or `inventory.json`.

## Limitations to report accurately

- Existing parser is heuristic OCR, not a robust ML model. Needs Tesseract installed on Mac (`brew install tesseract`).
- `raw_text` currently contains the extracted item name, not a verbatim OCR line.
- Confidence is `None` because no per-product OCR confidence is computed.
- OCR can still miss quantities and misread item names. Users should review/correct before saving.
- Duplicate detection is approximate and can merge similar names on the same receipt.
- Chat is **rule-based** and does not use a language model. Don't describe as LLM-backed.
- No participant data should be used as demo seed data without permission/redaction.
