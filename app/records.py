"""Structured outputs written by the agent: orders (OMS-ready), CRM tasks and call logs.

Files are JSONL so each record is one line that a downstream OMS / CRM connector can
consume. orders.csv is a flat line-level export for quick inspection in Excel.
"""
from __future__ import annotations

import csv
import json
import threading
from pathlib import Path

from .data import ROOT

OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)
_lock = threading.Lock()


def append(kind: str, record: dict) -> None:
    with _lock:
        with open(OUT / f"{kind}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        if kind == "orders":
            path = OUT / "orders.csv"
            new = not path.exists()
            with open(path, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["order_id", "created_at", "retailer_id", "distributor_id", "sku_id", "product",
                                "quantity_units", "unit_price_inr", "line_value_inr", "order_value_inr", "status"])
                for ln in record["lines"]:
                    w.writerow([record["order_id"], record["created_at"], record["retailer_id"],
                                record["distributor_id"], ln["sku_id"], ln["product"], ln["quantity_units"],
                                ln["unit_price_inr"], ln["line_value_inr"], record["order_value_inr"],
                                record["confirmation_status"]])


def read(kind: str, limit: int = 200) -> list:
    path = OUT / f"{kind}.jsonl"
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()[-limit:]
    return [json.loads(x) for x in lines if x.strip()][::-1]
