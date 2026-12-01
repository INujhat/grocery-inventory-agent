"""Adapter connecting our existing receipt OCR prototype to the team's shared contract.

The parser is deliberately isolated: Streamlit and chat modules should call this
service, rather than importing OCR directly. This scanner is a prototype and can
make mistakes, so all rows must be reviewed before saving.
"""
import hashlib
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from parser import process_image


def _open_image(uploaded_file):
    """Accept Streamlit UploadedFile, a file object, bytes, or a file path."""
    if isinstance(uploaded_file, (bytes, bytearray)):
        source = BytesIO(uploaded_file)
    elif isinstance(uploaded_file, (str, Path)):
        source = str(uploaded_file)
    elif hasattr(uploaded_file, "getvalue"):
        source = BytesIO(uploaded_file.getvalue())
    elif hasattr(uploaded_file, "read"):
        source = BytesIO(uploaded_file.read())
    else:
        raise ValueError("Please supply an image file or uploaded image.")
    try:
        with Image.open(source) as im:
            im.load()
            # Phone photos store rotation as metadata; apply it before OCR.
            return ImageOps.exif_transpose(im).convert("RGB")
    except (OSError, UnidentifiedImageError, ValueError) as exc:
        raise ValueError("Could not read this receipt image. Please upload a JPG or PNG.") from exc


def scan_receipt(uploaded_file):
    """Return receipt items using the proposed ReceiptItem dictionary contract.

    OCR confidence is None because the existing Tesseract pipeline does not
    calculate trustworthy item-level confidence. raw_text keeps the extracted
    item description, not a guaranteed verbatim OCR line.
    """
    image = _open_image(uploaded_file)
    _ocr_text, rows = process_image(image)
    output = []
    for row in rows:
        output.append({
            "name": str(row["item"]),
            "quantity": row.get("quantity", 1),
            "unit": None,
            "raw_text": str(row["item"]),
            "confidence": None,
        })
    return output


def receipt_fingerprint(items):
    """Identify a receipt by what was scanned, so saving it twice can be noticed."""
    lines = sorted(
        "{}|{}".format(item.get("raw_text") or item.get("name"), item.get("quantity"))
        for item in items
    )
    return hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()


def save_reviewed_items(items, db_path=None, fingerprint=None):
    """Save only user-reviewed receipt items to the team's shared inventory.

    inventory.add_many provides validation and atomic saves. Bad rows raise
    ValueError rather than silently being discarded. Invalid OCR results should
    be corrected in the UI before calling this function.
    """
    if not isinstance(items, list):
        raise ValueError("Reviewed items must be a list.")
    clean_items = []
    for row in items:
        if not isinstance(row, dict):
            raise ValueError("Each reviewed item must be a dictionary.")
        clean_items.append({
            "name": row.get("name"),
            "quantity": 1 if row.get("quantity") is None else row.get("quantity"),
            "unit": row.get("unit"),
            "expires_on": row.get("expires_on"),
        })
    from inventory import add_many
    extra = {"receipt": fingerprint} if fingerprint else {}
    return add_many(clean_items, source="receipt", db_path=db_path, **extra)
