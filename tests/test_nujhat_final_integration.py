"""Final scanner->inventory integration tests (no actual OCR dependency)."""
from io import BytesIO
from PIL import Image
import pytest
import receipt_service
from inventory import get_item, list_items
from chat_assistant import handle_message


def _photo():
    data = BytesIO()
    Image.new("RGB", (80, 40), "white").save(data, "PNG")
    return data.getvalue()


def test_scanner_extracts_real_service_results(monkeypatch):
    monkeypatch.setattr(receipt_service, "process_image", lambda image: (
        "BANANAS 2", [{"item": "BANANAS", "quantity": 2}]
    ))
    output = receipt_service.scan_receipt(_photo())
    assert len(output) == 1
    assert output[0]["name"] == "BANANAS"
    assert output[0]["quantity"] == 2


def test_reviewed_receipt_persists_into_inventory_and_chat(tmp_path):
    db = str(tmp_path / "grocery.db")
    receipt_service.save_reviewed_items([
        {"name": "Bananas", "quantity": 2, "unit": None},
    ], db_path=db)
    assert get_item("Bananas", db_path=db)["quantity"] == 2
    assert any(row["name"] == "banana" for row in list_items(db_path=db))
    reply = handle_message("Do I have bananas?", db_path=db)
    assert "banana" in reply["reply"].lower()


def test_bad_receipt_image_is_rejected():
    with pytest.raises(ValueError):
        receipt_service.scan_receipt(b"not-an-image")


def test_empty_review_does_not_change_inventory(tmp_path):
    db = str(tmp_path / "empty.db")
    receipt_service.save_reviewed_items([], db_path=db)
    assert list_items(db_path=db) == []
