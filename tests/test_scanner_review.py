import io

import pytest
from PIL import Image

import receipt_service
from parser import parse_lines


@pytest.mark.parametrize(
    "line, name, quantity",
    [
        ("CASHEWS 6.99", "CASHEWS", 1),
        ("NUTELLA 4.49", "NUTELLA", 1),
        ("MEDJOOL DATES 5.99", "MEDJOOL DATES", 1),
        ("TOTAL CEREAL 3.99", "TOTAL CEREAL", 1),
        ("TAXI COOKIES 2.00", "TAXI COOKIES", 1),
        ("CHICKEN TENDER 7.99", "CHICKEN TENDER", 1),
        ("MILK QTY 2 5.98", "MILK", 2),
        ("MILK 2 @ 5.98", "MILK", 2),
        ("MILK 2 @ 2.99 5.98", "MILK", 2),
    ],
)
def test_groceries_are_kept(line, name, quantity):
    assert [(r["item"], r["quantity"]) for r in parse_lines(line)] == [(name, quantity)]


@pytest.mark.parametrize(
    "line",
    ["SUBTOTAL 12.00", "SUB TOTAL 12.00", "TOTAL 12.99", "GRAND TOTAL $12.99",
     "TAX 1 7.250% 0.50", "SALES TAX 0.50", "CASH 20.00", "CASH BACK 5.00",
     "CHANGE DUE 1.01", "VISA TEND 12.99", "DEBIT CARD 12.99", "BALANCE DUE 12.99",
     "YOU SAVED 2.00", "TOTAL SAVINGS 2.00", "COUPON 1.00", "AMOUNT PAID 12.99",
     "QTY 2 5.98", "GROCERY TAX (1.5%) 0.45", "FOOD TAX 0.45", "IL STATE TAX 6.25% 1.02",
     "GROCERY TAX 1.5% 0.45 F"],
)
def test_summary_lines_are_skipped(line):
    assert parse_lines(line) == []


def test_photo_orientation_is_applied():
    image = Image.new("RGB", (40, 20))
    exif = image.getexif()
    exif[274] = 6  # rotate 90 degrees
    data = io.BytesIO()
    image.save(data, "JPEG", exif=exif)
    assert receipt_service._open_image(data.getvalue()).size == (20, 40)
