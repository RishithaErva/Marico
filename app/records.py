"""Structured outputs written by the agent: orders (OMS-ready), CRM tasks and call logs, stored in SQLite.

Each record is stored in proper columns (for SQL queries and reports) plus its full JSON, which is what the
API returns and what a downstream OMS / CRM connector would consume. orders.csv is a line-level export.
"""
from __future__ import annotations

import csv
import io
import json

from . import db

KINDS = {"orders": "created_at", "tasks": "created_at", "calls": "started_at"}


def append(kind: str, record: dict) -> None:
    db.insert(kind, record)


def read(kind: str, limit: int = 200) -> list:
    """Newest first."""
    if kind not in KINDS:
        raise ValueError(kind)
    rows = db.query(f"SELECT record_json FROM {kind} ORDER BY {KINDS[kind]} DESC, rowid DESC LIMIT ?", (limit,))
    return [json.loads(r["record_json"]) for r in rows]


def orders_csv() -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["order_id", "created_at", "retailer_id", "distributor_id", "sku_id", "product", "quantity_units",
                "unit_price_inr", "line_value_inr", "order_value_inr", "status"])
    for r in db.query("""SELECT o.order_id, o.created_at, o.retailer_id, o.distributor_id, l.sku_id, l.product,
                                l.quantity_units, l.unit_price_inr, l.line_value_inr, o.order_value_inr, o.status
                         FROM orders o JOIN order_lines l USING (order_id) ORDER BY o.created_at, l.sku_id"""):
        w.writerow(list(r))
    return out.getvalue()


def last_order(retailer_id: str) -> tuple:
    """The shop's latest confirmed order placed through this system: (created_at, {sku_id: quantity})."""
    row = db.query("SELECT order_id, created_at FROM orders WHERE retailer_id = ? ORDER BY created_at DESC LIMIT 1",
                   (retailer_id,))
    if not row:
        return "", {}
    lines = db.query("SELECT sku_id, quantity_units FROM order_lines WHERE order_id = ?", (row[0]["order_id"],))
    return row[0]["created_at"], {r["sku_id"]: r["quantity_units"] for r in lines}


def last_contact(retailer_id: str, exclude_call: str = "") -> dict:
    """What a human rep would remember about this shop: how the last call went, and anything still open
    (a callback they asked for, a complaint not yet resolved). Kept tiny: it goes into the model's context."""
    out = {}
    row = db.query("SELECT started_at, outcome, order_id, summary FROM calls WHERE retailer_id = ? AND call_id != ? "
                   "ORDER BY started_at DESC LIMIT 1", (retailer_id, exclude_call))
    if row:
        r = row[0]
        out["last_call"] = {"date": (r["started_at"] or "")[:10], "outcome": r["outcome"],
                            "summary": (r["summary"] or "")[:120]}
    open_tasks = []
    for t in db.query("SELECT record_json FROM tasks WHERE retailer_id = ? AND status = 'open' AND type IN "
                      "('callback','complaint','escalation') ORDER BY created_at DESC LIMIT 2", (retailer_id,)):
        j = json.loads(t["record_json"])
        detail = j.get("when") or j.get("details") or j.get("reason") or ""
        open_tasks.append(f"{j['type']} ({j['created_at'][:10]}): {str(detail)[:80]}")
    if open_tasks:
        out["open_items"] = open_tasks
    return out
