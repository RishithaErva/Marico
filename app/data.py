"""In-memory view of the master data, loaded from the SQLite database (app/db.py).

The database is seeded from the synthetic Marico workbook on first start. Stock reservations and
do-not-call flags are written through to the database, so they survive a restart. In production these
lookups would be replaced by the DMS / OMS / CRM APIs (see docs).
"""
from __future__ import annotations

import datetime as dt
import threading
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import db
from .db import ROOT  # noqa: F401  (re-exported)


@dataclass
class Product:
    sku_id: str
    brand: str
    name: str
    pack_size: str
    category: str
    mrp: float
    price: float  # distributor billing price, used for order value
    selling_unit: str
    moq: int

    @property
    def label(self) -> str:
        return f"{self.name} {self.pack_size}"


@dataclass
class Retailer:
    retailer_id: str
    name: str
    city: str
    state: str
    language: str
    outlet_type: str
    segment: str
    distributor_id: str
    contact_id: str
    monthly_sales: float
    # preferences
    calling_window: str = ""
    preferred_brands: List[str] = field(default_factory=list)
    purchase_frequency_days: int = 30
    typical_order_value: float = 0
    cross_sell_opportunity: str = ""
    do_not_call: bool = False


@dataclass
class HistoryRow:
    retailer_id: str
    sku_id: str
    order_date: dt.date
    last_qty: int
    prev_qty: int
    avg_monthly_qty: int
    days_since: int


@dataclass
class StockRow:
    distributor_id: str
    sku_id: str
    available: int
    status: str
    last_updated: str
    held_by_others: int = 0


class DataStore:
    """Thread-safe in-memory view of the database (fast lookups during a call), with stock reservation."""

    def __init__(self):
        self.products: Dict[str, Product] = {
            r["sku_id"]: Product(r["sku_id"], r["brand"], r["product_name"], r["pack_size"], r["category"],
                                 r["mrp_inr"], r["billing_price_inr"], r["selling_unit"], r["moq_units"])
            for r in db.query("SELECT * FROM products ORDER BY sku_id")}
        self.retailers: Dict[str, Retailer] = {
            r["retailer_id"]: Retailer(
                retailer_id=r["retailer_id"], name=r["retailer_name"], city=r["city"], state=r["state"],
                language=r["language"], outlet_type=r["outlet_type"], segment=r["segment"],
                distributor_id=r["distributor_id"], contact_id=r["contact_id"], monthly_sales=r["monthly_sales_inr"],
                calling_window=r["calling_window"] or "",
                preferred_brands=[b.strip() for b in (r["preferred_brands"] or "").split(",") if b.strip()],
                purchase_frequency_days=r["purchase_frequency_days"] or 30,
                typical_order_value=r["typical_order_value_inr"] or 0,
                cross_sell_opportunity=r["cross_sell_opportunity"] or "", do_not_call=bool(r["do_not_call"]))
            for r in db.query("SELECT * FROM retailers ORDER BY retailer_id")}
        self.history: Dict[str, List[HistoryRow]] = {}
        for r in db.query("SELECT * FROM purchase_history"):
            h = HistoryRow(r["retailer_id"], r["sku_id"], dt.date.fromisoformat(r["order_date"]), r["last_qty"],
                           r["prev_qty"], r["avg_monthly_qty"], r["days_since"])
            self.history.setdefault(h.retailer_id, []).append(h)
        self._local = threading.local()  # per-request planning snapshot; stock itself lives only in the database

        # "As of" date for the snapshot: order date + days since last order, which is
        # consistent across the purchase history. Used as the prototype's "today".
        dates = [h.order_date + dt.timedelta(days=h.days_since) for rows in self.history.values() for h in rows]
        self.as_of: dt.date = max(set(dates), key=dates.count) if dates else dt.date.today()

    # ---- lookups -------------------------------------------------------------
    def retailer(self, retailer_id: str) -> Optional[Retailer]:
        return self.retailers.get(retailer_id.strip().upper())

    def product(self, sku_id: str) -> Optional[Product]:
        return self.products.get(sku_id.strip().upper())

    def stock_for(self, distributor_id: str, sku_id: str, exclude_call: str = "") -> StockRow:
        """LIVE stock from the shared database (never a cached copy: other calls and other servers change it).
        available = units at the distributor minus what other live calls are holding for their orders."""
        snap = getattr(self._local, "snapshot", None)
        if snap is not None:  # planning screens: one bulk read instead of a query per SKU
            free, status = snap.get((distributor_id, sku_id), (0, "Not stocked"))
            return StockRow(distributor_id, sku_id, free, status, "")
        st = db.stock(distributor_id, sku_id, exclude_call)
        return StockRow(distributor_id, sku_id, st["free"], st["status"], "", st["held_by_others"])

    def planning_snapshot(self):
        """Context manager: freeze one consistent stock read for a whole planning pass (100 shops x SKUs)."""
        store = self

        class _Snap:
            def __enter__(self):
                store._local.snapshot = db.all_stock()

            def __exit__(self, *exc):
                store._local.snapshot = None
        return _Snap()

    def refresh_do_not_call(self) -> None:
        """Another server may have recorded a do-not-call request: re-read the flags."""
        dnc = db.do_not_call_ids()
        for r in self.retailers.values():
            r.do_not_call = r.retailer_id in dnc

    def set_do_not_call(self, retailer_id: str) -> None:
        self.retailers[retailer_id].do_not_call = True
        db.set_do_not_call(retailer_id)

    def reserve(self, distributor_id: str, lines: List[Tuple[str, int]], call_id: str = "") -> None:
        """Allocate stock for a confirmed order (simulates OMS allocation): one locked database transaction,
        safe across calls and server processes. Raises ValueError if any line no longer fits."""
        db.reserve_stock(distributor_id, lines, call_id)


_store: Optional[DataStore] = None


def get_store() -> DataStore:
    global _store
    if _store is None:
        _store = DataStore()
    return _store
