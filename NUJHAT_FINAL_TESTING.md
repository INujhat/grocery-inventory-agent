# Final handoff: Receipt OCR and inventory integration

## Scope
The UI uses `receipt_service.scan_receipt()` for actual receipt images and
`save_reviewed_items()` for confirmed items. It does **not** support recognizing
photos of unpackaged grocery products or provide reliable OCR confidence scores.

## Test locally

```bash
python3 -m pip install -r requirements-dev.txt -r requirements-scanner.txt
python3 -m pytest -q
python3 -m streamlit run app.py
```

Install the external OCR engine on macOS if missing: `brew install tesseract`.

## Final manual acceptance checklist
- [ ] Upload a real receipt photo; items detected match the photo (verify by eye)
- [ ] Edit an incorrect name and quantity before saving
- [ ] Remove an unwanted receipt item
- [ ] Save; confirm items appear via **My inventory**
- [ ] Ask **Do I have bananas?** (or a grocery actually added) and get a relevant answer
- [ ] Use an item; verify the saved quantity changes
- [ ] Restart the app; saved inventory is still present
- [ ] Try invalid image or no recognizable groceries; app responds without crashing
- [ ] Do not save the same receipt twice unless intentionally adding twice
- [ ] Have another person run the final workflow and record observations

## Known limitations
- Receipt OCR is imperfect and requires user review; check every item.
- The quantity warning is a heuristic for unusually large values, not real OCR confidence.
- Chat is rule-based and supports only limited English phrasing.
- Inventory is local SQLite, not a synchronized cloud service.
- Demo should use actual receipts, not mock data.

## Handoff
Once automated tests and manual workflow pass, submit a PR with `app.py`,
`tests/test_nujhat_final_integration.py`, and this file. Merge this into the
branch used by the final project PR before final merge to `main`.
