"""Reset the SQLite database (data/marico.db). Stop the server first.

  .venv/bin/python scripts/reset_db.py         # reload master data (stock, do-not-call flags...) from the
                                               #   Excel workbook; keeps orders, tasks and call logs
  .venv/bin/python scripts/reset_db.py --all   # also delete all orders, tasks and call logs
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from app import db  # noqa: E402

wipe = "--all" in sys.argv
c = db.conn()
with db.lock, c:
    tables = ["stock_holds", "call_sessions", "purchase_history", "distributor_stock", "retailers", "products"]
    if wipe:
        tables = ["order_lines", "orders", "tasks", "calls"] + tables
    for t in tables:
        c.execute(f"DELETE FROM {t}")
db.import_workbook(c, db.WORKBOOK)
print(f"{db.path()}: master data reloaded from {db.WORKBOOK.name}"
      + ("; orders, tasks and calls deleted" if wipe else "; orders, tasks and calls kept"))
for t in ["retailers", "products", "purchase_history", "distributor_stock", "orders", "tasks", "calls"]:
    print(f"  {t:18s} {db.query(f'SELECT COUNT(*) FROM {t}')[0][0]}")
