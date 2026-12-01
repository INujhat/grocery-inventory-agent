"""Scanner contract tests; works with the team's pytest setup."""
from io import BytesIO

import pytest
from PIL import Image

import receipt_service


def test_scan_receipt_maps_original_parser_to_contract(monkeypatch):
    monkeypatch.setattr(receipt_service, "process_image", lambda image: ("OCR TEXT", [
        {"item":"FLAT ANCHOVIES 2 OZ TIN", "quantity":2, "price":"2.98"},
        {"item":"A-AVOCADOS EACH HASS", "quantity":3, "price":"2.97"},
    ]))
    b = BytesIO()
    Image.new("RGB", (20, 20), "white").save(b, format="PNG")
    result = receipt_service.scan_receipt(b.getvalue())
    assert result[0] == {"name":"FLAT ANCHOVIES 2 OZ TIN", "quantity":2,
                         "unit":None, "raw_text":"FLAT ANCHOVIES 2 OZ TIN", "confidence":None}
    assert result[1]["quantity"] == 3


def test_invalid_receipt_rejected():
    with pytest.raises(ValueError):
        receipt_service.scan_receipt(b"not an image")


def test_save_uses_shared_inventory_contract(monkeypatch):
    import sys
    class FakeInventory:
        @staticmethod
        def add_many(items, source="receipt", db_path=None):
            assert source == "receipt"
            assert db_path == "/tmp/test.db"
            assert items == [{"name":"Eggs", "quantity":2, "unit":None, "expires_on":None}]
            return [{"name":"eggs", "quantity":2}]
    monkeypatch.setitem(sys.modules, "inventory", FakeInventory())
    assert len(receipt_service.save_reviewed_items([{"name":"Eggs", "quantity":2}],
                                                   db_path="/tmp/test.db")) == 1


def test_parse_receipt_known_limitations():
    from parser import parse_lines
    lines = "FLAT ANCHOVIES 2 OZ TIN 1.49\nFLAT ANCHOVIES 2 OZ TIN 1.49\nA-AVOCADOS EACH HASS 40CT 2.97\n3 EA @ 0.99/EA\nBAG FEE 0.40"
    items = parse_lines(lines)
    assert len(items) == 2
    assert items[0]["quantity"] == 2
    assert items[1]["quantity"] == 3
