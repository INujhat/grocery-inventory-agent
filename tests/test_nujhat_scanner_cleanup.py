"""Regression tests for real-world checkout receipt artifacts."""
from io import BytesIO
from PIL import Image
import receipt_service


def test_barcode_and_flag_removed_but_original_preserved(monkeypatch):
    monkeypatch.setattr(receipt_service, "process_image", lambda image: ("", [
        {"item": "PAPRIKA 007874225458 F", "quantity": 1},
    ]))
    b = BytesIO()
    Image.new("RGB", (20, 20), "white").save(b, format="PNG")
    items = receipt_service.scan_receipt(b.getvalue())
    assert items[0]["name"] == "PAPRIKA"
    assert items[0]["raw_text"] == "PAPRIKA 007874225458 F"


def test_payment_skipped_and_identical_items_grouped(monkeypatch):
    monkeypatch.setattr(receipt_service, "process_image", lambda image: ("", [
        {"item": "AMEX CREDIT TEND", "quantity": 1},
        {"item": "GROCERY TAX (1.5%)", "quantity": 1},
        {"item": "MARUCHAN CU 143", "quantity": 2},
        {"item": "MARUCHAN CU 143", "quantity": 2},
        {"item": "MARUCHAN CU 144", "quantity": 2},
    ]))
    b = BytesIO()
    Image.new("RGB", (20, 20), "white").save(b, format="PNG")
    items = receipt_service.scan_receipt(b.getvalue())
    assert [(x["name"], x["quantity"]) for x in items] == [
        ("MARUCHAN CU 143", 4), ("MARUCHAN CU 144", 2)
    ]


def test_real_product_names_survive():
    assert receipt_service._clean_scanned_name("TOTAL CEREAL") == "TOTAL CEREAL"
    assert receipt_service._clean_scanned_name("MARUCHAN CU 143") == "MARUCHAN CU 143"
