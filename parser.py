"""Small offline receipt OCR prototype. Not a production receipt parser."""
import re
from difflib import SequenceMatcher
from PIL import Image, ImageOps, ImageEnhance, ImageFilter
import pytesseract

# Words that never name a grocery item. Whole words only, so NUTELLA is not "tel".
SKIP = re.compile(
    r'(?i)\b(?:sub\s*total|visa|mastercard|receipt|transaction|thank\s+you|thanks|savings|'
    r'payment|auth|authorization|approval|approved|loyalty|discounts?|coupons?|item\s+count|'
    r'number\s+of\s+items)\b|www\.|https?:'
)
# Words that also appear in product names (TOTAL CEREAL, CHICKEN TENDER). A line is
# skipped only if it contains one of these and nothing but label words.
LABELS = {'amount', 'paid', 'total', 'tax', 'change', 'cash', 'credit', 'debit', 'balance', 'saved', 'tender',
          'store', 'date', 'time', 'qty', 'price', 'phone', 'tel'}
FILLERS = {'amt', 'back', 'card', 'description', 'due', 'grand', 'item', 'items',
           'net', 'order', 'pay', 'tend', 'usd', 'you', 'your'}
# P3 improvement: exclude non-product charges before turning OCR text into inventory.
NON_PRODUCT = re.compile(r'(?i)\b(?:bottle\s*deposit|deposit|bag\s*fee|bag\s*charge|sales\s*tax|service\s*fee|delivery\s*fee|tip|gratuity)\b')
PRICE = re.compile(r'(?<!\d)\$?\d{1,4}[.,]\d{2}(?!\d)')
QTY_PREFIX = re.compile(r'(?i)^\s*(\d+)\s*(?:x|@|ea\b|pcs?\b)\s*')
QTY_SUFFIX = re.compile(r'(?i)\b(?:x|qty)\s*(\d+)\b')
# "MILK 2 @" or "MILK 2 @ 2.99" left over once the line total is removed.
QTY_AT_SUFFIX = re.compile(r'(?i)\s+(\d{1,2})\s*@\s*(?:\$?\d+[.,]\d{2}(?:\s*/\s*ea)?)?\s*$')

def ocr_image(image):
    img = image.convert('RGB')
    if img.width < 1200:
        img = img.resize((img.width * 2, img.height * 2))
    gray = ImageOps.grayscale(img)
    gray = ImageEnhance.Contrast(gray).enhance(1.8)
    gray = gray.filter(ImageFilter.SHARPEN)
    return pytesseract.image_to_string(gray, config='--psm 6')

# P3: Quantities are sometimes printed on a SECOND line after the product.
# e.g., AVOCADOS ... 2.97 / 3 EA @ 0.99/EA.
# Handles both '3 EA @ 0.99/EA' and '4 @ $2.49'.
# Only a whole quantity-detail line can update the preceding product. An inline
# product such as "2 @ 1.99 TOMATOES 3.98" must NOT modify the previous item.
FOLLOWING_QUANTITY = re.compile(
    r"(?i)^\s*(\d{1,2})\s*(?:(?:EA|E4|64|PCS?)\s*(?:@|6|a)?|(?:@|x))"
    r"\s*\$?(\d+[.,]\d{2})"
    r"(?:(?:\s*/\s*|\s+)(?:EA|EACH|LB|PCS?))?"
    r"(?:\s+\$?\d+[.,]\d{2})?"  # optional printed extended total
    r"(?:\s+[A-Z])?\.?\s*$"  # optional flag or final punctuation
)
# Some retailers print an entire product on one line with the quantity and unit
# price first. Keep it as its OWN product rather than treating it as a detail line.
INLINE_QTY_ITEM = re.compile(
    r"(?i)^\s*(\d{1,2})\s*@\s*\$?(\d+[.,]\d{2})\s+"
    r"(.+?)\s+\$?(\d+[.,]\d{2})(?:\s+[A-Z])?\s*$"
)
# Anchored receipt payment/summary patterns; don't reject products such as
# "TOTAL CEREAL" or "TAXI COOKIES" merely because of a word fragment.
PAYMENT_SUMMARY = re.compile(
    r"(?i)^\s*(?:(?:CASH|EBT(?:\s+FOOD)?|SNAP|AMEX|VISA|MASTERCARD|"
    r"DISCOVER|DEBIT|CREDIT)(?:\s+(?:FOOD|CREDIT|DEBIT))?\s+"
    r"(?:TEND(?:ER)?|PAY(?:MENT)?|PAID|RECEIVED)\b|"
    r"CHANGE(?:\s+DUE)?(?=\s+\$?\d+[.,]\d{2}\b)|SUB\s*TOTAL\b|"
    r"TOTAL(?:\s+DUE|\s+AMOUNT)?(?=\s+\$?\d+[.,]\d{2}\b)|"
    r"TAX(?=\s*(?:[$\d.(]|$)))"
)


def similar_product(a, b, price_a, price_b):
    # Require identical unit prices and highly similar names to avoid merging
    # different products that merely have similar descriptions.
    try:
        if abs(float(price_a) - float(price_b)) > .001:
            return False
    except (ValueError, TypeError):
        return False
    a, b = normalize_name(a), normalize_name(b)
    if a == b:
        return True
    # Distinct printed numbers often identify distinct SKUs or product sizes.
    if re.findall(r'\b\d+\b', a) != re.findall(r'\b\d+\b', b):
        return False
    return min(len(a), len(b)) >= 12 and SequenceMatcher(None, a, b).ratio() >= 0.87


def normalize_name(value):
    # Remove stray punctuation/OCR artifacts around the ends, but preserve
    # meaningful hyphens and interior product names.
    value = re.sub(r"^[^A-Za-z0-9]+", "", str(value))
    value = re.sub(r"[^A-Za-z0-9)]+$", "", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value.upper()

# A tax charge such as "GROCERY TAX (1.5%) 0.45": nothing but amounts follows the word,
# apart from an optional one-letter flag. TAX COOKIES would still be an item.
TAX_LINE = re.compile(r'(?i)\btax\b(?=[^a-z]*(?:\b[a-z]\b[^a-z]*)?$)')


def is_label_line(line):
    """Return True for totals, payment and header lines."""
    words = [w for w in re.findall(r'[a-z]+', line.lower()) if len(w) > 1]
    return any(w in LABELS for w in words) and all(w in LABELS | FILLERS for w in words)


def parse_lines(text):
    rows = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        # Skip monetary summary lines before trying to interpret quantities.
        if PAYMENT_SUMMARY.search(line):
            continue
        # A complete inline quantity/price/product/total line is a new product.
        inline = INLINE_QTY_ITEM.fullmatch(line)
        if inline:
            qty = int(inline.group(1))
            unit_price = float(inline.group(2).replace(',', '.'))
            raw_name = inline.group(3)
            total_price = float(inline.group(4).replace(',', '.'))
            if (1 <= qty <= 100 and abs(qty * unit_price - total_price) <= 0.03
                    and not (SKIP.search(raw_name) or NON_PRODUCT.search(raw_name)
                             or is_label_line(raw_name) or TAX_LINE.search(raw_name))):
                name = normalize_name(raw_name)
                if name and len(re.sub(r'[^A-Za-z]', '', name)) >= 3:
                    rows.append({'item': name, 'quantity': qty,
                                 'price': f'{total_price:.2f}'})
                    continue
        # Receipt quantity detail printed *below* the purchased item.
        qty_line = FOLLOWING_QUANTITY.fullmatch(line)
        if qty_line:
            # Quantity-only lines are not products, even if they appear first.
            # Never allow their unit price to be parsed as a fake grocery.
            if rows:
                qty = int(qty_line.group(1))
                unit_price = float(qty_line.group(2).replace(',', '.'))
                previous = rows[-1]
                try:
                    total = float(previous['price'])
                except (ValueError, TypeError):
                    total = -1
                # Only attach quantity if the preceding total matches.
                if 1 < qty <= 100 and abs(total - qty * unit_price) <= 0.03:
                    previous['quantity'] = qty
            continue
        if (len(line) < 4 or SKIP.search(line) or NON_PRODUCT.search(line)
                or is_label_line(line) or TAX_LINE.search(line)):
            continue
        # OCR can garble 'Deposit'; a charge with bottle/fee is not grocery.
        if re.search(r'(?i)\bbag\s*f[e3][e3]\b', line):
            continue
        # Deposits usually show as a tiny charge; don't exclude bottled groceries.
        if re.search(r'(?i)\bbottle\b', line) and re.search(r'(?<!\d)0[.,](?:0\d|1\d|2[0-5])(?!\d)', line):
            continue
        prices = list(PRICE.finditer(line))
        if not prices:
            continue
        price_match = prices[-1]
        item_part = line[:price_match.start()].strip(' .-$:|')
        if not item_part or len(re.sub(r'[^A-Za-z]', '', item_part)) < 3:
            continue
        qty = 1
        p = QTY_PREFIX.match(item_part)
        at = QTY_AT_SUFFIX.search(item_part)
        if at:
            qty = int(at.group(1))
            item_part = item_part[:at.start()]
        elif p:
            qty = int(p.group(1))
            item_part = item_part[p.end():]
        else:
            suffix = QTY_SUFFIX.search(item_part)
            if suffix:
                qty = int(suffix.group(1))
                item_part = QTY_SUFFIX.sub('', item_part)
        name = normalize_name(item_part)
        if name:
            rows.append({'item': name, 'quantity': qty, 'price': price_match.group().replace('$', '').replace(',', '.')})

    # Combine duplicate product lines on the receipt into one editable row.
    merged = []
    for row in rows:
        existing = next((old for old in merged if similar_product(old['item'], row['item'], old['price'], row['price'])), None)
        if existing is None:
            merged.append(dict(row))
        else:
            existing['quantity'] += row['quantity']
            try:
                existing['price'] = f"{float(existing['price']) + float(row['price']):.2f}"
            except (ValueError, TypeError):
                pass
    return merged

def process_image(image):
    text = ocr_image(image)
    return text, parse_lines(text)
