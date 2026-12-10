"""Deterministic business logic: who to call, what to recommend, how much, and what to cross-sell.

Kept out of the LLM on purpose: these numbers must be explainable, auditable and
consistent across calls. The LLM only *phrases* them.
"""
from __future__ import annotations

import datetime as dt
import math
from dataclasses import asdict, dataclass
from typing import List, Optional

from .data import DataStore, Product, Retailer

# Cross_Sell_Opportunity values in Retailer_Preferences -> candidate SKUs, in priority order.
CROSS_SELL_RULES = {
    "Parachute 200 ml to 500 ml trade-up": ["P001"],
    "Saffola Gold replenishment": ["P006", "P007"],
    "Livon / Set Wet personal care cross-sell": ["P012", "P013", "P014", "P015"],
    "Saffola Oats cross-sell": ["P009", "P010", "P011"],
}

MAX_REPLENISH_ITEMS = 4


@dataclass
class Recommendation:
    sku_id: str
    label: str
    reason: str
    suggested_qty: int
    available_stock: int
    stock_status: str
    unit_price: float
    last_qty: Optional[int] = None
    avg_monthly_qty: Optional[int] = None
    days_since_last_order: Optional[int] = None
    est_units_left: Optional[int] = None

    def to_dict(self):
        return {k: v for k, v in asdict(self).items() if v is not None}


def _est_units_left(last_qty: int, avg_monthly: int, days_since: int) -> int:
    """Rough shelf estimate: what was bought last time minus expected sell-through since."""
    return max(0, round(last_qty - avg_monthly * days_since / 30))


def replenishment(store: DataStore, r: Retailer) -> List[Recommendation]:
    """Rank SKUs the retailer already buys by how likely they are running low.

    suggested qty = expected sales over one purchase cycle - estimated units still on shelf,
    rounded up, never below last order's "floor" of 1 and never above distributor stock.
    """
    recs = []
    cycle = max(7, r.purchase_frequency_days)
    for h in store.history.get(r.retailer_id, []):
        p = store.products.get(h.sku_id)
        if not p or h.avg_monthly_qty <= 0:
            continue
        left = _est_units_left(h.last_qty, h.avg_monthly_qty, h.days_since)
        need = math.ceil(h.avg_monthly_qty * cycle / 30) - left
        urgency = 1 - (left / h.last_qty if h.last_qty else 0)  # 1.0 = probably sold out
        if need <= 0:
            continue
        s = store.stock_for(r.distributor_id, h.sku_id)
        qty = min(max(need, p.moq), s.available)
        recs.append((urgency, h.avg_monthly_qty * p.price, Recommendation(
            sku_id=p.sku_id, label=p.label, reason="regular item; going by their usual ordering, it may be running low (estimate, not their actual stock)" if urgency >= 0.5 else "regular item",
            suggested_qty=qty, available_stock=s.available, stock_status=s.status, unit_price=p.price,
            last_qty=h.last_qty, avg_monthly_qty=h.avg_monthly_qty, days_since_last_order=h.days_since,
            est_units_left=left,
        )))
    recs.sort(key=lambda x: (-x[0], -x[1]))
    return [r for _, _, r in recs[:MAX_REPLENISH_ITEMS]]


def alternatives(store: DataStore, distributor_id: str, sku_id: str, limit: int = 2) -> List[dict]:
    """In-stock substitutes for an unavailable SKU: same product other pack first, then same brand+category, then category."""
    base = store.products.get(sku_id)
    if not base:
        return []
    scored = []
    for p in store.products.values():
        if p.sku_id == sku_id:
            continue
        s = store.stock_for(distributor_id, p.sku_id)
        if s.available <= 0:
            continue
        if p.name == base.name:
            rank = 0
        elif p.brand == base.brand and p.category == base.category:
            rank = 1
        elif p.category == base.category:
            rank = 2
        else:
            continue
        scored.append((rank, abs(p.price - base.price), p, s))
    scored.sort(key=lambda x: (x[0], x[1]))
    return [{"sku_id": p.sku_id, "label": p.label, "unit_price": p.price, "available_stock": s.available}
            for _, _, p, s in scored[:limit]]


def cross_sell(store: DataStore, r: Retailer, exclude: Optional[set] = None) -> Optional[Recommendation]:
    """ONE contextual cross-sell / upsell: from the preference sheet's flagged opportunity,
    else a preferred-brand SKU the retailer doesn't buy yet. Must be in stock."""
    exclude = set(exclude or set())
    bought = {h.sku_id for h in store.history.get(r.retailer_id, [])}
    flagged = list(CROSS_SELL_RULES.get(r.cross_sell_opportunity, []))
    # Fallback when the flagged opportunity is unavailable (out of stock / already being replenished):
    # a preferred-brand SKU the outlet doesn't stock yet.
    fallback = [p.sku_id for p in store.products.values() if p.brand in r.preferred_brands and p.sku_id not in bought]
    is_new_range = r.cross_sell_opportunity not in ("Saffola Gold replenishment",)
    candidates = [(sku, r.cross_sell_opportunity) for sku in flagged
                  if not (is_new_range and sku in bought and len(flagged) > 1)]
    candidates += [(sku, "preferred brand, not yet stocked in this outlet") for sku in fallback]
    for sku, reason in candidates:
        if sku in exclude:
            continue
        p: Product = store.products[sku]
        s = store.stock_for(r.distributor_id, sku)
        if s.available <= 0:
            continue
        own = next((h for h in store.history.get(r.retailer_id, []) if h.sku_id == sku), None)
        if own:  # already buys it (e.g. replenishment flag): one cycle's worth
            qty = math.ceil(own.avg_monthly_qty * r.purchase_frequency_days / 30)
        else:  # new to this outlet: small trial, ~1 week of the outlet's median SKU, min 2
            hist = sorted(h.avg_monthly_qty for h in store.history.get(r.retailer_id, []))
            typical = hist[len(hist) // 2] if hist else 4
            qty = max(2, math.ceil(typical / 4))
        qty = max(1, min(qty, s.available))
        return Recommendation(sku_id=sku, label=p.label, reason=_pitch(store, r, p, reason, own), suggested_qty=qty,
                              available_stock=s.available, stock_status=s.status, unit_price=p.price)
    return None


def _pitch(store: DataStore, r: Retailer, p: Product, flag: str, own) -> str:
    """A factual, data-backed reason for the cross-sell (the LLM must not invent selling points)."""
    hist = store.history.get(r.retailer_id, [])
    if flag == "Parachute 200 ml to 500 ml trade-up":
        small = store.products["P002"]
        per_small, per_big = small.price / 200, p.price / 500
        return (f"Trade-up: the 500 ml pack costs Rs {per_big:.2f} per ml vs Rs {per_small:.2f} per ml for 200 ml "
                f"(billing price), so better value per ml for the shop.")
    if own:
        return f"They buy {p.label} regularly (about {own.avg_monthly_qty} per month); last order {own.days_since} days ago."
    same_cat = [store.products[h.sku_id].label for h in hist
                if store.products[h.sku_id].category == p.category and h.sku_id != p.sku_id]
    if same_cat:
        return f"They already sell {p.category.lower()} products like {same_cat[0]}; {p.label} is a related item they don't stock yet."
    brands = {store.products[h.sku_id].brand for h in hist}
    if p.brand in brands:
        return f"They already stock {p.brand} products; {p.label} is a {p.brand} item they don't carry yet."
    return f"{p.label} is a {p.category.lower()} item not yet stocked in this outlet; worth a try."


# ---- call planning --------------------------------------------------------------
def _system_order(retailer_id: str):
    """(days ago, {sku: qty}) of the shop's latest order placed through this system, or (None, {}).
    The workbook history stops at its data date; orders taken on our calls are newer and count too."""
    try:
        from . import records
        at, lines = records.last_order(retailer_id)
        if not at:
            return None, {}
        return max(0, (dt.datetime.now() - dt.datetime.fromisoformat(at)).days), lines
    except Exception:  # no database (e.g. offline analysis): plan from the workbook alone
        return None, {}


def call_priority(store: DataStore, r: Retailer) -> dict:
    """Should we call this retailer today, and how important is the call?"""
    hist = store.history.get(r.retailer_id, [])
    days_since_any = min((h.days_since for h in hist), default=999)
    placed_days, placed = _system_order(r.retailer_id)
    if placed_days is not None:
        days_since_any = min(days_since_any, placed_days)
    due_ratio = days_since_any / max(1, r.purchase_frequency_days)
    recs = replenishment(store, r)
    expected_value = sum(x.suggested_qty * x.unit_price for x in recs)
    ordered = "today" if placed_days == 0 else f"{placed_days} days ago"
    if r.do_not_call:
        decision, why = "skip", "Do-not-call flag"
    elif due_ratio >= 0.8:
        decision, why = "call", f"{days_since_any} days since last order vs {r.purchase_frequency_days}-day cycle"
    elif placed_days is not None and placed_days == days_since_any:
        # They ordered with us recently: no "probably run out" call on top of that.
        left = max(0, round(0.8 * r.purchase_frequency_days) - placed_days)
        decision, why = "wait", f"ordered {ordered} on our call; next order due in about {left} days"
    elif any((x.est_units_left or 0) == 0 for x in recs):
        decision, why = "call", "a product they buy regularly has probably run out (estimated from past orders)"
    else:
        decision, why = "wait", f"not due yet ({days_since_any}/{r.purchase_frequency_days} days)"
    return {
        "retailer_id": r.retailer_id, "name": r.name, "city": r.city, "language": r.language,
        "distributor_id": r.distributor_id, "calling_window": r.calling_window, "decision": decision,
        "reason": why, "due_ratio": round(due_ratio, 2), "expected_order_value": round(expected_value),
        "priority_score": round(due_ratio * expected_value) if decision == "call" else 0,
    }


def daily_call_plan(store: DataStore) -> List[dict]:
    plan = [call_priority(store, r) for r in store.retailers.values()]
    plan.sort(key=lambda x: (x["decision"] != "call", x["calling_window"], -x["priority_score"]))
    return plan
