"""Evaluate parser using manually transcribed ground truth.
Run: python evaluate.py samples/truth.json

Format: [{"image":"samples/receipt1.jpg", "items":[{"item":"Milk", "quantity":1}]}]
Names are compared by normalized exact match; receipt abbreviations may count as errors.
"""
import json
import re
import sys
from pathlib import Path
from PIL import Image
from parser import process_image

def norm(t): return re.sub(r'[^a-z0-9]+', '', str(t).lower())

def main(path):
    records = json.loads(Path(path).read_text())
    total = correct_items = correct_qty = 0
    for rec in records:
        img_path = Path(rec['image'])
        if not img_path.is_absolute(): img_path = Path(path).resolve().parent.parent / img_path
        _, pred = process_image(Image.open(img_path))
        matched = set()
        n_items = n_qty = 0
        for actual in rec['items']:
            total += 1
            for ix, found in enumerate(pred):
                if ix not in matched and norm(actual['item']) == norm(found['item']):
                    matched.add(ix); correct_items += 1; n_items += 1
                    if int(actual['quantity']) == int(found['quantity']): correct_qty += 1; n_qty += 1
                    break
        print(f"{img_path.name}: {n_items}/{len(rec['items'])} item names, {n_qty}/{len(rec['items'])} item+quantities")
        if len(pred) != len(rec['items']): print(f'  Extracted {len(pred)} rows for {len(rec["items"])} actual products')
    if not total: print('No ground-truth items'); return
    print(f'\nItem-name recall: {correct_items}/{total} = {correct_items/total:.1%}')
    print(f'Item+quantity recall: {correct_qty}/{total} = {correct_qty/total:.1%}')
    print('Note: exact normalized item names; abbreviations and OCR misspellings count as errors.')
if __name__ == '__main__':
    if len(sys.argv) != 2: sys.exit('Usage: python evaluate.py samples/truth.json')
    main(sys.argv[1])
