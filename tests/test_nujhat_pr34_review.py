"""Regressions from review of PR #34: valid products and quantity detail lines."""
import pytest
from parser import parse_lines


@pytest.mark.parametrize("receipt,name", [
    ("TOTAL 2% GREEK YOGURT 4.99", "TOTAL 2% GREEK YOGURT"),
    ("CHANGE UP SNACK 2.49", "CHANGE UP SNACK"),
    ("TOTAL CEREAL 3.99", "TOTAL CEREAL"),
    ("SNAP PEAS 1.99", "SNAP PEAS"),
])
def test_genuine_product_kept(receipt, name):
    assert [row["item"] for row in parse_lines(receipt)] == [name]


@pytest.mark.parametrize("receipt", [
    "TOTAL 13.99", "TOTAL $13.99", "CHANGE DUE 2.00",
    "CHANGE 2.00", "SUBTOTAL 12.99", "CASH TEND 20.00",
    "EBT FOOD TEND 11.00", "SNAP TEND 8.99", "TAX 1 6.5% 0.45",
])
def test_payment_lines_not_grocery_items(receipt):
    assert parse_lines(receipt) == []


@pytest.mark.parametrize("detail", [
    "3 EA @ 0.99/EA 2.97",
    "3 EA @ 0.99/EA F",
    "3 EA @ 0.99/EA.",
    "3 @ $0.99 ea",
    "3 EA @ 0.99/EA",
])
def test_following_quantity_variants(detail):
    rows = parse_lines("AVOCADOS 2.97\n" + detail)
    assert [(r["item"], r["quantity"]) for r in rows] == [("AVOCADOS", 3)]


@pytest.mark.parametrize("detail", [
    "3 EA @ 0.99/EA 2.97",
    "3 EA @ 0.99/EA F",
    "3 @ $0.99 ea",
])
def test_quantity_detail_alone_never_becomes_grocery(detail):
    assert parse_lines(detail) == []


def test_inline_tomatoes_after_same_total_does_not_change_prior_item():
    rows = parse_lines("MILK 3.98\n2 @ 1.99 TOMATOES 3.98")
    assert [(r["item"], r["quantity"]) for r in rows] == [
        ("MILK", 1), ("TOMATOES", 2)
    ]
