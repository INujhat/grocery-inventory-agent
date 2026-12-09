"""Deterministic grocery price comparison. No web scraping or fabricated live prices."""
from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass
from itertools import combinations
from typing import Iterable


@dataclass(frozen=True)
class Need:
    item: str
    quantity: float
    unit: str


@dataclass(frozen=True)
class Offer:
    store: str
    item: str
    package_qty: float
    unit: str
    package_price: float
    available: str
    price_source: str
    checked_at: str
    store_location: str = ""


@dataclass(frozen=True)
class Purchase:
    store: str
    item: str
    requested: float
    unit: str
    packages: int
    package_qty: float
    package_price: float
    total_price: float
    checked_at: str
    price_source: str
    store_location: str


@dataclass(frozen=True)
class Plan:
    purchases: tuple[Purchase, ...]
    subtotal: float
    stores: tuple[str, ...]
    unmatched: tuple[Need, ...]
    effective_cost: float


def key(s: str) -> str:
    return " ".join(str(s).lower().strip().split())


def load_catalog(csv_data: bytes | str) -> list[Offer]:
    if isinstance(csv_data, bytes):
        csv_data = csv_data.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(csv_data))
    required = {"store", "item", "package_qty", "unit", "package_price", "available", "price_source", "checked_at"}
    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
        raise ValueError(f"Catalog is missing columns: {', '.join(sorted(required - set(reader.fieldnames or [])))}")
    offers = []
    for number, row in enumerate(reader, start=2):
        try:
            qty = float(row["package_qty"])
            price = float(row["package_price"])
            availability = key(row["available"])
            if availability not in {"yes", "no", "unknown"}:
                raise ValueError("available must be yes, no, or unknown")
            if not (0 < qty <= 1_000_000 and 0 <= price <= 100_000) or not math.isfinite(qty + price):
                raise ValueError("invalid package quantity or price")
            if not all(row[c] and row[c].strip() for c in ("store", "item", "unit", "price_source", "checked_at")):
                raise ValueError("missing value")
            offers.append(Offer(row["store"].strip(), row["item"].strip(), qty, row["unit"].strip(), price, availability,
                                row["price_source"].strip(), row["checked_at"].strip(), (row.get("store_location") or "").strip()))
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(f"Invalid catalog row {number}: {exc}") from exc
    return offers


def _options_for(need: Need, offers: Iterable[Offer], allowed_stores: set[str]) -> list[Purchase]:
    matches = []
    for offer in offers:
        if (key(offer.store) not in allowed_stores or key(offer.item) != key(need.item) or
                key(offer.unit) != key(need.unit) or offer.available != "yes"):
            continue
        packages = math.ceil((need.quantity - 1e-10) / offer.package_qty)
        if packages <= 0:
            continue
        matches.append(Purchase(offer.store, need.item, need.quantity, need.unit, packages,
                                offer.package_qty, offer.package_price, round(packages * offer.package_price, 2),
                                offer.checked_at, offer.price_source, offer.store_location))
    return matches


def _make_plan(needs: list[Need], offers: list[Offer], chosen: tuple[str, ...], cost_per_extra_stop: float) -> Plan:
    purchases = []
    unmatched = []
    allowed = {key(store) for store in chosen}
    for need in needs:
        options = _options_for(need, offers, allowed)
        if not options:
            unmatched.append(need)
        else:
            purchases.append(min(options, key=lambda p: (p.total_price, key(p.store), p.packages)))
    subtotal = round(sum(p.total_price for p in purchases), 2)
    stores = tuple(sorted({p.store for p in purchases}))
    effective = round(subtotal + max(0, len(stores)-1)*cost_per_extra_stop, 2)
    return Plan(tuple(purchases), subtotal, stores, tuple(unmatched), effective)


def compare_plans(needs: list[Need], offers: list[Offer], extra_stop_cost: float = 0.0) -> dict[str, Plan | None]:
    """Only complete plans count as optimized; missing stock is reported separately."""
    if not needs:
        return {"cheapest": None, "fewest_stops": None, "best_with_travel": None, "unavailable": ()}
    if not 0 <= extra_stop_cost <= 1000:
        raise ValueError("extra_stop_cost must be between 0 and 1000")
    for need in needs:
        if not (0 < need.quantity <= 100000) or not math.isfinite(need.quantity):
            raise ValueError("Invalid shopping quantity")
    stores = sorted({o.store for o in offers if o.available == "yes"})
    # Exhaustive subsets, appropriate for small in-person retailer comparisons.
    if len(stores) > 10:
        raise ValueError("Compare no more than 10 stores at once")
    plans = []
    for n in range(1, len(stores)+1):
        for group in combinations(stores, n):
            plan = _make_plan(needs, offers, group, extra_stop_cost)
            if not plan.unmatched:
                plans.append(plan)
    all_plan = _make_plan(needs, offers, tuple(stores), extra_stop_cost)
    if not plans:
        return {"cheapest": None, "fewest_stops": None, "best_with_travel": None, "unavailable": all_plan.unmatched}
    return {
        "cheapest": min(plans, key=lambda p: (p.subtotal, len(p.stores), p.stores)),
        "fewest_stops": min(plans, key=lambda p: (len(p.stores), p.subtotal, p.stores)),
        "best_with_travel": min(plans, key=lambda p: (p.effective_cost, len(p.stores), p.subtotal)),
        "unavailable": (),
    }


def remove_owned_stock(needs: list[Need], inventory_items: list[dict]) -> list[Need]:
    """Subtract only exact matching names AND units, never assume unit conversions."""
    output = []
    for need in needs:
        owned = 0.0
        for item in inventory_items:
            if key(item.get("name", "")) == key(need.item) and key(item.get("unit") or "") == key(need.unit):
                owned += max(0, float(item.get("quantity", 0)))
        amount = round(max(0, need.quantity - owned), 4)
        if amount:
            output.append(Need(need.item, amount, need.unit))
    return output
