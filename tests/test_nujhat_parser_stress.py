"""Deterministic negative/stress tests for receipt text parsing.

Synthetic examples test parser behavior, not real-world OCR accuracy. All values
are constructed and checked with exact expected results (no silent deletions).
"""
import itertools
import pytest
from parser import parse_lines
from receipt_service import _is_payment_or_charge


@pytest.mark.parametrize('lead', [
    'OTHER ITEM 3.98', 'MILK 3.98', 'YOGURT 3.98',
])
def test_inline_product_never_rewrites_previous_item(lead):
    rows = parse_lines(lead + '\n2 @ 1.99 TOMATOES 3.98')
    assert len(rows) == 2
    assert rows[0]['item'] == lead.rsplit(' ', 1)[0]
    assert rows[0]['quantity'] == 1
    assert rows[1]['item'] == 'TOMATOES'
    assert rows[1]['quantity'] == 2


@pytest.mark.parametrize('tail', [
    '3 EA @ 0.99/EA', '3 @ 0.99',
])
def test_valid_following_quantity_still_works(tail):
    assert [(r['item'], r['quantity']) for r in parse_lines('AVOCADOS 2.97\n' + tail)] == [('AVOCADOS', 3)]


@pytest.mark.parametrize('label', [
    'CASH TEND', 'CASH TENDER', 'EBT FOOD TEND', 'EBT TEND',
    'SNAP TEND', 'CHANGE DUE', 'SUBTOTAL', 'SUB TOTAL',
    'TOTAL', 'TAX 1 6.5%', 'AMEX CREDIT TEND',
    'VISA TEND', 'DEBIT CARD', 'PAYMENT', 'EBT FOOD TENDER',
    'CASH PAYMENT', 'SNAP PAYMENT', 'TOTAL DUE', 'CHANGE',
])
@pytest.mark.parametrize('amount', ['1.99', '23.45', '0.50', '0.01', '9.99', '125.25', '999.99', '10.00', '2.49', '15.75'])
def test_financial_lines_never_become_groceries(label, amount):
    text = label + ' ' + amount
    assert parse_lines(text) == [], (label, amount)


@pytest.mark.parametrize('line', [
    'TOTAL CEREAL 3.99', 'TAXI COOKIES 2.00',
    'CASH EW PEANUTS 4.99', 'TENDER CHICKEN 6.99',
    'SNAP PEAS 2.49', 'CREDIT CRUNCH CEREAL 2.99',
    'MILK 2 @ 2.99 5.98', 'CASHEWS 6.99',
])
def test_legitimate_grocery_names_not_dropped(line):
    assert parse_lines(line), line


@pytest.mark.parametrize('line', [
    'CASH TEND', 'EBT FOOD TEND', 'SNAP TEND',
    'CHANGE DUE', 'SUBTOTAL', 'TOTAL',
])
def test_service_defense_against_payment_rows(line):
    assert _is_payment_or_charge(line)


@pytest.mark.parametrize('size', [1, 10, 35, 80])
def test_many_interspersed_payment_lines_preserve_product_count(size):
    products = [f'PRODUCT ALPHA {i:03d} 2.99' for i in range(1, size + 1)]
    lines = list(itertools.chain.from_iterable((p, 'CASH TEND 10.00', 'CHANGE DUE 1.00') for p in products))
    rows = parse_lines('\n'.join(lines))
    assert len(rows) == len(products)
    assert {r['item'] for r in rows} == {f'PRODUCT ALPHA {i:03d}' for i in range(1, size + 1)}
    assert all(r['quantity'] == 1 for r in rows)


def test_mismatched_quantity_detail_does_not_rewrite_previous():
    rows = parse_lines('AVOCADOS 2.97\n3 @ 0.10\nTOMATOES 3.98')
    assert [(r['item'], r['quantity']) for r in rows] == [('AVOCADOS', 1), ('TOMATOES', 1)]


@pytest.mark.parametrize('line', [
    'TOTAL 2% GREEK YOGURT 4.99',
    'CHANGE UP SNACK 2.49',
    'TOTAL CEREAL 3.99',
    'SNAP PEAS 2.49',
])
def test_genuine_product_kept_by_both_filters(line):
    rows = parse_lines(line)
    assert len(rows) == 1, (line, rows)
    assert _is_payment_or_charge(rows[0]['item']) is False, rows[0]


@pytest.mark.parametrize('name', [
    'TOTAL', 'TOTAL DUE', 'TOTAL AMOUNT',
    'SUBTOTAL', 'SUB TOTAL', 'CHANGE', 'CHANGE DUE', 'TAX',
])
def test_exact_summary_label_rejected_by_receipt_service(name):
    assert _is_payment_or_charge(name) is True, name
