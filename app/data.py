"""Loads the synthetic Marico workbook into an in-memory data store.

The workbook is treated as the system of record for the prototype. In production
these lookups would be replaced by the DMS / OMS / CRM APIs (see docs).
"""
from __future__ import annotations

import datetime as dt
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = ROOT / "Marico_Synthetic_Data.xlsx"


def _rows(wb, sheet: str) -> List[dict]:
    ws = wb[sheet]
    it = ws.iter_rows(values_only=True)
    header = [str(h).strip() for h in next(it)]
    out = []
    for r in it:
        if not any(v not in (None, "") for v in r):
            continue
        out.append({h: (v.strip() if isinstance(v, str) else v) for h, v in zip(header, r)})
    return out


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


class DataStore:
    """Thread-safe in-memory view of the workbook, with simulated stock reservation."""

    def __init__(self, path: Path = WORKBOOK):
        wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
        self.readme = {r["SYNTHETIC DATA PACK"]: r.get(list(r.keys())[1]) for r in _rows(wb, "README")}
        self.products: Dict[str, Product] = {}
        for r in _rows(wb, "Product_Master"):
            p = Product(
                sku_id=r["SKU_ID"], brand=r["Brand"], name=r["Product_Name"], pack_size=r["Pack_Size"],
                category=r["Category"], mrp=float(r["MRP_INR"]), price=float(r["Distributor_Billing_Price_INR"]),
                selling_unit=r["Selling_Unit"], moq=int(r.get("MOQ_Units") or 1),
            )
            self.products[p.sku_id] = p

        self.retailers: Dict[str, Retailer] = {}
        for r in _rows(wb, "Retailer_Master"):
            self.retailers[r["Retailer_ID"]] = Retailer(
                retailer_id=r["Retailer_ID"], name=r["Retailer_Name"], city=r["City"], state=r["State"],
                language=r["Preferred_Language"], outlet_type=r["Outlet_Type"], segment=r["Retailer_Segment"],
                distributor_id=r["Distributor_ID"], contact_id=r["Synthetic_Contact_ID"],
                monthly_sales=float(r["Estimated_Monthly_Sales_INR"] or 0),
            )
        for r in _rows(wb, "Retailer_Preferences"):
            ret = self.retailers.get(r["Retailer_ID"])
            if not ret:
                continue
            ret.calling_window = r["Preferred_Calling_Window"] or ""
            ret.preferred_brands = [b.strip() for b in str(r["Preferred_Brands"] or "").split(",") if b.strip()]
            ret.purchase_frequency_days = int(r["Purchase_Frequency_Days"] or 30)
            ret.typical_order_value = float(r["Typical_Order_Value_INR"] or 0)
            ret.cross_sell_opportunity = r["Cross_Sell_Opportunity"] or ""
            ret.do_not_call = str(r["Do_Not_Call_Flag"]).strip().lower() == "yes"
            # Preferences sheet language wins if the two sheets ever disagree.
            if r.get("Preferred_Language"):
                ret.language = r["Preferred_Language"]

        self.history: Dict[str, List[HistoryRow]] = {}
        for r in _rows(wb, "Purchase_History"):
            d = r["Order_Date"]
            d = d.date() if isinstance(d, dt.datetime) else dt.date.fromisoformat(str(d)[:10])
            h = HistoryRow(r["Retailer_ID"], r["SKU_ID"], d, int(r["Last_Order_Quantity_Units"]),
                           int(r["Previous_Order_Quantity_Units"]), int(r["Average_Monthly_Quantity_Units"]),
                           int(r["Days_Since_Last_Order"]))
            self.history.setdefault(h.retailer_id, []).append(h)

        self.stock: Dict[Tuple[str, str], StockRow] = {}
        for r in _rows(wb, "Distributor_Inventory"):
            s = StockRow(r["Distributor_ID"], r["SKU_ID"], int(r["Available_Stock_Units"] or 0),
                         r["Stock_Status"], str(r["Last_Updated"])[:10])
            self.stock[(s.distributor_id, s.sku_id)] = s

        self.scenarios = _rows(wb, "Call_Scenarios")
        wb.close()
        self._lock = threading.Lock()

        # "As of" date for the snapshot: order date + days since last order, which is
        # consistent across the purchase history. Used as the prototype's "today".
        dates = [h.order_date + dt.timedelta(days=h.days_since) for rows in self.history.values() for h in rows]
        self.as_of: dt.date = max(set(dates), key=dates.count) if dates else dt.date.today()

    # ---- lookups -------------------------------------------------------------
    def retailer(self, retailer_id: str) -> Optional[Retailer]:
        return self.retailers.get(retailer_id.strip().upper())

    def product(self, sku_id: str) -> Optional[Product]:
        return self.products.get(sku_id.strip().upper())

    def stock_for(self, distributor_id: str, sku_id: str) -> StockRow:
        row = self.stock.get((distributor_id, sku_id))
        if row is None:  # SKU not stocked by this distributor at all
            return StockRow(distributor_id, sku_id, 0, "Not stocked", "")
        return row

    def reserve(self, distributor_id: str, lines: List[Tuple[str, int]]) -> None:
        """Atomically decrement stock for a confirmed order (simulates OMS allocation)."""
        with self._lock:
            for sku, qty in lines:
                if self.stock_for(distributor_id, sku).available < qty:
                    raise ValueError(f"Insufficient stock for {sku}")
            for sku, qty in lines:
                row = self.stock[(distributor_id, sku)]
                row.available -= qty
                if row.available == 0:
                    row.status = "Out of stock"


_store: Optional[DataStore] = None


def get_store() -> DataStore:
    global _store
    if _store is None:
        _store = DataStore()
    return _store
