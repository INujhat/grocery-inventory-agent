from pathlib import Path

from streamlit.testing.v1 import AppTest

import db
import inventory

DEMO = Path(__file__).resolve().parent.parent / "prototype_demo.py"


def app():
    # AppTest cannot upload files, so replace the uploader and the OCR step.
    import runpy

    import streamlit as st

    import receipt_service

    class Upload:
        def getvalue(self):
            return b"receipt"

    real = st.file_uploader, st.image, receipt_service.scan_receipt
    st.file_uploader = lambda *args, **kwargs: Upload()
    st.image = lambda *args, **kwargs: None
    receipt_service.scan_receipt = lambda raw: [
        {"name": "EGGS", "quantity": 2, "unit": None, "raw_text": "EGGS", "confidence": None}
    ]
    try:
        runpy.run_path(st.session_state["demo"])
    finally:
        st.file_uploader, st.image, receipt_service.scan_receipt = real


def test_a_receipt_can_only_be_saved_once(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DEFAULT_DB_PATH", tmp_path / "demo.db")
    at = AppTest.from_function(app, default_timeout=30)
    at.session_state["demo"] = str(DEMO)
    at.run()

    def save_button():
        return next(b for b in at.button if b.label.startswith("Save"))

    save_button().click().run()
    assert not at.exception
    assert save_button().disabled
    at.run()
    assert save_button().disabled
    assert [(r["name"], r["quantity"]) for r in inventory.list_items()] == [("egg", 2)]
