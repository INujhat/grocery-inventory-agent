# Fake receipt items for building the review step.
# Each item follows the ReceiptItem format from docs/CONTRACT.md.
# Later, this gets replaced by Nujhat's real scanner (receipt_service.scan_receipt).


def fake_scan_receipt(photo):
    """Pretend to read a receipt photo and return the items found on it."""
    return [
        {
            "name": "Bananas",
            "quantity": 6,
            "unit": None,
            "raw_text": "BANANAS 6 @ 0.29",
            "confidence": 0.95,
        },
        {
            # A misread like in Carla's P3 session: "5K" was read as 5000
            "name": "Buldak noodles",
            "quantity": 5000,
            "unit": "packs",
            "raw_text": "5K BULDAK HOT CHKN",
            "confidence": 0.40,
        },
        {
            "name": "Whole milk",
            "quantity": 1,
            "unit": "gallon",
            "raw_text": "WHL MILK GAL",
            "confidence": 0.90,
        },
        {
            "name": "Avocados",
            "quantity": 3,
            "unit": None,
            "raw_text": "AVOCADOS 3 @ 0.99",
            "confidence": 0.92,
        },
    ]