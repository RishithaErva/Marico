"""SQLite database: master data (imported once from the Excel workbook) and everything the agent writes
(orders, order lines, CRM tasks, call logs with transcripts).

One file, no server: data/marico.db (override with DB_PATH). Open it with any SQLite tool, e.g.
    sqlite3 data/marico.db "select order_id, retailer_name, order_value_inr from orders"
Production would use a managed SQL database (Postgres) behind the OMS / CRM APIs; the schema carries over.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Iterable, List, Optional

ROOT = Path(__file__).resolve().parent.parent
WORKBOOK = ROOT / "Marico_Synthetic_Data.xlsx"
DEFAULT_PATH = ROOT / "data" / "marico.db"

SCHEMA = """
-- master data (from Marico_Synthetic_Data.xlsx)
CREATE TABLE IF NOT EXISTS products (
    sku_id TEXT PRIMARY KEY, brand TEXT NOT NULL, product_name TEXT NOT NULL, pack_size TEXT NOT NULL,
    category TEXT, mrp_inr REAL NOT NULL, billing_price_inr REAL NOT NULL, selling_unit TEXT NOT NULL,
    moq_units INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS retailers (
    retailer_id TEXT PRIMARY KEY, retailer_name TEXT NOT NULL, city TEXT, state TEXT, language TEXT,
    outlet_type TEXT, segment TEXT, distributor_id TEXT NOT NULL, contact_id TEXT, monthly_sales_inr REAL,
    calling_window TEXT, preferred_brands TEXT, purchase_frequency_days INTEGER, typical_order_value_inr REAL,
    cross_sell_opportunity TEXT, do_not_call INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS purchase_history (
    retailer_id TEXT NOT NULL REFERENCES retailers, sku_id TEXT NOT NULL REFERENCES products,
    order_date TEXT NOT NULL, last_qty INTEGER, prev_qty INTEGER, avg_monthly_qty INTEGER, days_since INTEGER,
    PRIMARY KEY (retailer_id, sku_id));
CREATE TABLE IF NOT EXISTS distributor_stock (
    distributor_id TEXT NOT NULL, sku_id TEXT NOT NULL REFERENCES products, available_units INTEGER NOT NULL,
    stock_status TEXT, last_updated TEXT, PRIMARY KEY (distributor_id, sku_id));

-- written by the agent
CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, retailer_id TEXT NOT NULL, retailer_name TEXT,
    distributor_id TEXT NOT NULL, channel TEXT, call_id TEXT, language TEXT, order_value_inr REAL NOT NULL,
    status TEXT NOT NULL, cross_sell_accepted INTEGER, record_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS order_lines (
    order_id TEXT NOT NULL REFERENCES orders, sku_id TEXT NOT NULL, product TEXT, quantity_units INTEGER NOT NULL,
    unit_price_inr REAL NOT NULL, line_value_inr REAL NOT NULL, PRIMARY KEY (order_id, sku_id));
CREATE TABLE IF NOT EXISTS tasks (
    task_id TEXT PRIMARY KEY, type TEXT NOT NULL, created_at TEXT NOT NULL, call_id TEXT, retailer_id TEXT,
    retailer_name TEXT, status TEXT, assigned_to TEXT, record_json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS calls (
    call_id TEXT PRIMARY KEY, retailer_id TEXT, channel TEXT, started_at TEXT, ended_at TEXT, outcome TEXT,
    order_id TEXT, language_final TEXT, turns INTEGER, summary TEXT, record_json TEXT NOT NULL);
-- concurrency: several calls / several server processes share this database
CREATE TABLE IF NOT EXISTS stock_holds (       -- stock set aside for an order still being taken on a live call
    call_id TEXT NOT NULL, distributor_id TEXT NOT NULL, sku_id TEXT NOT NULL, qty INTEGER NOT NULL,
    expires_at TEXT NOT NULL, PRIMARY KEY (call_id, sku_id));
CREATE INDEX IF NOT EXISTS idx_holds ON stock_holds(distributor_id, sku_id, expires_at);
CREATE TABLE IF NOT EXISTS call_sessions (     -- live call state, so any server can continue any call
    call_id TEXT PRIMARY KEY, retailer_id TEXT NOT NULL, active INTEGER NOT NULL, version INTEGER NOT NULL,
    updated_at TEXT NOT NULL, busy_by TEXT, busy_until TEXT, served_by TEXT, state BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS idx_sessions_retailer ON call_sessions(retailer_id, active);
CREATE INDEX IF NOT EXISTS idx_orders_retailer ON orders(retailer_id, created_at);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status, type);
CREATE INDEX IF NOT EXISTS idx_calls_retailer ON calls(retailer_id, started_at);
"""

_conn: Optional[sqlite3.Connection] = None
_path: Optional[Path] = None
lock = threading.RLock()  # one shared connection; FastAPI runs sync endpoints on several threads


def path() -> Path:
    return _path or Path(os.getenv("DB_PATH") or DEFAULT_PATH)


def use(p) -> None:
    """Point at another database file (tests use a throwaway one)."""
    global _conn, _path
    with lock:
        if _conn:
            _conn.close()
        _conn, _path = None, Path(p)


def conn() -> sqlite3.Connection:
    global _conn
    with lock:
        if _conn is None:
            p = path()
            p.parent.mkdir(parents=True, exist_ok=True)
            # timeout = wait up to 10 s when another server process holds the lock, instead of failing
            # (several processes may even be creating the database at the same moment).
            c = sqlite3.connect(p, check_same_thread=False, timeout=10)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA busy_timeout=10000")
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA foreign_keys=ON")
            c.executescript(SCHEMA)
            cols = {r[1] for r in c.execute("PRAGMA table_info(tasks)")}
            if "due_at" not in cols:  # databases created before call-back reminders existed
                try:
                    c.execute("ALTER TABLE tasks ADD COLUMN due_at TEXT")
                    c.commit()
                except sqlite3.OperationalError as e:  # another server process added it at the same moment
                    if "duplicate column" not in str(e):
                        raise
            c.execute("CREATE INDEX IF NOT EXISTS idx_tasks_due ON tasks(type, status, due_at)")
            _conn = c
            if not c.execute("SELECT 1 FROM products LIMIT 1").fetchone():
                import_workbook(c, WORKBOOK)
                if _path is None:  # the real database only (not test databases)
                    import_old_jsonl(c, ROOT / "outputs")
        return _conn


def query(sql: str, args: Iterable = ()) -> List[sqlite3.Row]:
    with lock:
        return conn().execute(sql, tuple(args)).fetchall()


# ---------------------------------------------------------------------------------------------- import
def _rows(wb, sheet: str) -> List[dict]:
    it = wb[sheet].iter_rows(values_only=True)
    header = [str(h).strip() for h in next(it)]
    return [{h: (v.strip() if isinstance(v, str) else v) for h, v in zip(header, r)}
            for r in it if any(v not in (None, "") for v in r)]


def _date(v) -> str:
    return (v.date() if isinstance(v, dt.datetime) else dt.date.fromisoformat(str(v)[:10])).isoformat()


def import_workbook(c: sqlite3.Connection, workbook: Path) -> None:
    """Load the synthetic data pack into the master tables (first start, or scripts/reset_db.py)."""
    import openpyxl
    wb = openpyxl.load_workbook(workbook, data_only=True, read_only=True)
    with c:
        c.executemany("INSERT OR REPLACE INTO products VALUES (?,?,?,?,?,?,?,?,?)", [
            (r["SKU_ID"], r["Brand"], r["Product_Name"], r["Pack_Size"], r["Category"], float(r["MRP_INR"]),
             float(r["Distributor_Billing_Price_INR"]), r["Selling_Unit"], int(r.get("MOQ_Units") or 1))
            for r in _rows(wb, "Product_Master")])
        prefs = {r["Retailer_ID"]: r for r in _rows(wb, "Retailer_Preferences")}
        rows = []
        for r in _rows(wb, "Retailer_Master"):
            p = prefs.get(r["Retailer_ID"], {})
            rows.append((r["Retailer_ID"], r["Retailer_Name"], r["City"], r["State"],
                         p.get("Preferred_Language") or r["Preferred_Language"],  # preferences sheet wins
                         r["Outlet_Type"], r["Retailer_Segment"], r["Distributor_ID"], r["Synthetic_Contact_ID"],
                         float(r["Estimated_Monthly_Sales_INR"] or 0), p.get("Preferred_Calling_Window") or "",
                         str(p.get("Preferred_Brands") or ""), int(p.get("Purchase_Frequency_Days") or 30),
                         float(p.get("Typical_Order_Value_INR") or 0), p.get("Cross_Sell_Opportunity") or "",
                         int(str(p.get("Do_Not_Call_Flag")).strip().lower() == "yes")))
        c.executemany("INSERT OR REPLACE INTO retailers VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
        c.executemany("INSERT OR REPLACE INTO purchase_history VALUES (?,?,?,?,?,?,?)", [
            (r["Retailer_ID"], r["SKU_ID"], _date(r["Order_Date"]), int(r["Last_Order_Quantity_Units"]),
             int(r["Previous_Order_Quantity_Units"]), int(r["Average_Monthly_Quantity_Units"]),
             int(r["Days_Since_Last_Order"])) for r in _rows(wb, "Purchase_History")])
        c.executemany("INSERT OR REPLACE INTO distributor_stock VALUES (?,?,?,?,?)", [
            (r["Distributor_ID"], r["SKU_ID"], int(r["Available_Stock_Units"] or 0), r["Stock_Status"],
             str(r["Last_Updated"])[:10]) for r in _rows(wb, "Distributor_Inventory")])
    wb.close()


def import_old_jsonl(c: sqlite3.Connection, folder: Path) -> None:
    """One-time move of records from the earlier file-based version (outputs/*.jsonl) into the database."""
    for kind in ("orders", "tasks", "calls"):
        f = folder / f"{kind}.jsonl"
        if f.exists():
            for line in f.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    insert(kind, json.loads(line), c)


# ---------------------------------------------------------------------------------------------- writes
def insert(kind: str, rec: dict, c: Optional[sqlite3.Connection] = None) -> None:
    c = c or conn()
    j = json.dumps(rec, ensure_ascii=False)
    with lock, c:
        if kind == "orders":
            c.execute("INSERT OR IGNORE INTO orders VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (
                rec["order_id"], rec["created_at"], rec["retailer_id"], rec.get("retailer_name"),
                rec["distributor_id"], rec.get("channel"), rec.get("call_id"), rec.get("language"),
                rec["order_value_inr"], rec.get("confirmation_status", "CONFIRMED"),
                int(bool(rec.get("cross_sell_accepted"))), j))
            c.executemany("INSERT OR IGNORE INTO order_lines VALUES (?,?,?,?,?,?)", [
                (rec["order_id"], ln["sku_id"], ln.get("product"), ln["quantity_units"], ln["unit_price_inr"],
                 ln["line_value_inr"]) for ln in rec["lines"]])
        elif kind == "tasks":
            c.execute("INSERT OR IGNORE INTO tasks (task_id, type, created_at, call_id, retailer_id, retailer_name, "
                      "status, assigned_to, record_json, due_at) VALUES (?,?,?,?,?,?,?,?,?,?)", (
                          rec["id"], rec["type"], rec["created_at"], rec.get("call_id"), rec.get("retailer_id"),
                          rec.get("retailer_name"), rec.get("status"), rec.get("assigned_to"), j, rec.get("due_at")))
        elif kind == "calls":
            c.execute("INSERT OR REPLACE INTO calls VALUES (?,?,?,?,?,?,?,?,?,?,?)", (
                rec["call_id"], rec.get("retailer_id"), rec.get("channel"), rec.get("started_at"),
                rec.get("ended_at"), rec.get("outcome"), rec.get("order_id"), rec.get("language_final"),
                rec.get("turns"), rec.get("summary"), j))
        else:
            raise ValueError(kind)


# ---------------------------------------------------------------------------------------------- concurrency
# Several calls run at once, possibly on several server processes sharing this file. SQLite lets one writer
# at a time; BEGIN IMMEDIATE takes the write lock *before* reading, so "check stock, then take it" can never
# interleave with another call doing the same (no overselling, no lost updates).
HOLD_MINUTES = 15  # a hold lapses if a call dies without hanging up properly


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


@contextmanager
def write_txn():
    with lock:
        c = conn()
        c.execute("BEGIN IMMEDIATE")
        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise


def _stock(c, distributor_id: str, sku_id: str, exclude_call: str = "") -> dict:
    row = c.execute("SELECT available_units, stock_status FROM distributor_stock WHERE distributor_id=? AND sku_id=?",
                    (distributor_id, sku_id)).fetchone()
    held = c.execute("SELECT COALESCE(SUM(qty),0) FROM stock_holds WHERE distributor_id=? AND sku_id=? "
                     "AND call_id != ? AND expires_at > ?", (distributor_id, sku_id, exclude_call, _now())).fetchone()[0]
    units = row[0] if row else 0
    return {"units": units, "held_by_others": held, "free": max(0, units - held),
            "status": row[1] if row else "Not stocked"}


def stock(distributor_id: str, sku_id: str, exclude_call: str = "") -> dict:
    """Live stock: units at the distributor, minus what other live calls are holding."""
    with lock:
        return _stock(conn(), distributor_id, sku_id, exclude_call)


def all_stock() -> dict:
    """(distributor, sku) -> free units, in one query (for planning screens)."""
    rows = query("""SELECT s.distributor_id, s.sku_id, s.available_units - COALESCE(
                        (SELECT SUM(h.qty) FROM stock_holds h WHERE h.distributor_id = s.distributor_id
                         AND h.sku_id = s.sku_id AND h.expires_at > ?), 0) AS free, s.stock_status
                    FROM distributor_stock s""", (_now(),))
    return {(r[0], r[1]): (max(0, r[2]), r[3]) for r in rows}


def hold_stock(call_id: str, distributor_id: str, sku_id: str, qty: int) -> dict:
    """Set aside qty for this call (replacing its previous hold on the SKU), if that much is free."""
    with write_txn() as c:
        st = _stock(c, distributor_id, sku_id, exclude_call=call_id)
        if qty > st["free"]:
            return {"ok": False, **st}
        until = (dt.datetime.now() + dt.timedelta(minutes=HOLD_MINUTES)).isoformat(timespec="seconds")
        c.execute("INSERT OR REPLACE INTO stock_holds VALUES (?,?,?,?,?)", (call_id, distributor_id, sku_id, qty, until))
        c.execute("DELETE FROM stock_holds WHERE expires_at <= ?", (_now(),))  # tidy lapsed holds
        return {"ok": True, **st}


def release_holds(call_id: str, sku_id: Optional[str] = None) -> None:
    with write_txn() as c:
        if sku_id:
            c.execute("DELETE FROM stock_holds WHERE call_id=? AND sku_id=?", (call_id, sku_id))
        else:
            c.execute("DELETE FROM stock_holds WHERE call_id=?", (call_id,))


def reserve_stock(distributor_id: str, lines: List[tuple], call_id: str = "") -> None:
    """Allocate stock for a confirmed order in one locked transaction: every line must fit in what is free
    (other calls' holds excluded), else nothing changes. This call's holds become the real allocation."""
    with write_txn() as c:
        short = []
        for sku, qty in lines:
            st = _stock(c, distributor_id, sku, exclude_call=call_id)
            if st["free"] < qty:
                short.append(f"{sku}: {st['free']} free" + (f" ({st['held_by_others']} held by other live calls)"
                                                            if st["held_by_others"] else ""))
        if short:
            raise ValueError("Insufficient stock for " + "; ".join(short))
        for sku, qty in lines:
            c.execute("UPDATE distributor_stock SET available_units = available_units - ?, "
                      "stock_status = CASE WHEN available_units - ? <= 0 THEN 'Out of stock' ELSE stock_status END,"
                      " last_updated = ? WHERE distributor_id=? AND sku_id=?",
                      (qty, qty, dt.date.today().isoformat(), distributor_id, sku))
        c.execute("DELETE FROM stock_holds WHERE call_id=?", (call_id,))


# Live call sessions --------------------------------------------------------------------------------
ACTIVE_MINUTES = 30  # a call with no activity for this long no longer blocks a new call to the same shop


class Busy(Exception):
    """Another request (maybe on another server) is processing this call right now."""


def session_create(call_id: str, retailer_id: str, state: bytes, server: str) -> None:
    """Register a new live call, unless this shop already has one (two servers dialling the same retailer)."""
    with write_txn() as c:
        since = (dt.datetime.now() - dt.timedelta(minutes=ACTIVE_MINUTES)).isoformat(timespec="seconds")
        other = c.execute("SELECT call_id, served_by FROM call_sessions WHERE retailer_id=? AND active=1 AND "
                          "updated_at > ?", (retailer_id, since)).fetchone()
        if other:
            raise Busy(f"{retailer_id} is already on a live call ({other[0]}, on {other[1]}).")
        c.execute("INSERT INTO call_sessions VALUES (?,?,?,?,?,?,?,?,?)",
                  (call_id, retailer_id, 1, 1, _now(), None, None, server, state))


def session_claim(call_id: str, server: str, seconds: int = 90) -> tuple:
    """Take this call for one turn (a lease); returns (version, state). Raises Busy if another request has it."""
    with write_txn() as c:
        row = c.execute("SELECT version, state, busy_until FROM call_sessions WHERE call_id=?", (call_id,)).fetchone()
        if not row:
            raise KeyError(call_id)
        if row[2] and row[2] > _now():
            raise Busy("This call is being handled by another request right now.")
        until = (dt.datetime.now() + dt.timedelta(seconds=seconds)).isoformat(timespec="seconds")
        c.execute("UPDATE call_sessions SET busy_by=?, busy_until=? WHERE call_id=?", (server, until, call_id))
        return row[0], row[1]


def session_save(call_id: str, state: bytes, active: bool, server: str) -> int:
    """Store the call's new state and release the lease."""
    with write_txn() as c:
        c.execute("UPDATE call_sessions SET state=?, active=?, version=version+1, updated_at=?, busy_by=NULL, "
                  "busy_until=NULL, served_by=? WHERE call_id=?", (state, int(active), _now(), server, call_id))
        return c.execute("SELECT version FROM call_sessions WHERE call_id=?", (call_id,)).fetchone()[0]


def session_release(call_id: str) -> None:
    with write_txn() as c:
        c.execute("UPDATE call_sessions SET busy_by=NULL, busy_until=NULL WHERE call_id=?", (call_id,))


def session_peek(call_id: str) -> Optional[tuple]:
    """(version, state) without taking the lease (read-only views)."""
    row = query("SELECT version, state FROM call_sessions WHERE call_id=?", (call_id,))
    return (row[0][0], row[0][1]) if row else None


# Call-back reminders -----------------------------------------------------------------------------------
def open_callbacks() -> List[dict]:
    """Every call-back still to be made, soonest first (shared by all servers)."""
    rows = query("SELECT task_id, retailer_id, retailer_name, due_at, record_json FROM tasks "
                 "WHERE type='callback' AND status='open' ORDER BY due_at IS NULL, due_at")
    out = []
    for r in rows:
        j = json.loads(r["record_json"])
        out.append({"task_id": r["task_id"], "retailer_id": r["retailer_id"], "retailer_name": r["retailer_name"],
                    "due_at": r["due_at"], "when_said": j.get("when"), "reason": j.get("reason"),
                    "needs_human": j.get("needs_human", False)})
    return out


def close_callbacks(retailer_id: str, call_id: str) -> None:
    """The shop has been called back: earlier call-back tasks for it are done (a new 'call later' makes a new one)."""
    with write_txn() as c:
        for (tid, rj) in c.execute("SELECT task_id, record_json FROM tasks WHERE type='callback' AND status='open' "
                                   "AND retailer_id=? AND COALESCE(call_id,'') != ?", (retailer_id, call_id)).fetchall():
            j = json.loads(rj)
            j.update(status="done", done_by_call=call_id)
            c.execute("UPDATE tasks SET status='done', record_json=? WHERE task_id=?",
                      (json.dumps(j, ensure_ascii=False), tid))


def do_not_call_ids() -> set:
    return {r[0] for r in query("SELECT retailer_id FROM retailers WHERE do_not_call = 1")}


def set_do_not_call(retailer_id: str) -> None:
    with write_txn() as c:
        c.execute("UPDATE retailers SET do_not_call = 1 WHERE retailer_id = ?", (retailer_id,))
