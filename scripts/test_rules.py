"""Offline checks of the hard business rules (no LLM needed)."""
import sys; sys.path.insert(0, ".")
from app.data import get_store
from app.tools import CallSession, ToolRunner
from app import records
import tempfile, pathlib; records.OUT = pathlib.Path(tempfile.mkdtemp())  # keep test records out of outputs/

s = get_store()
def runner(rid):
    sess = CallSession(retailer=s.retailer(rid)); return sess, ToolRunner(s, sess)

ok = lambda c, m: print(("PASS " if c else "FAIL ") + m) or bool(c)
res = []
sess, t = runner("R003")
res.append(ok("error" in t.run("set_order_item", {"sku_id": "P001", "quantity_units": 5}), "no order edits before identity verified (CS15)"))
ctx = t.run("verify_identity", {"confirmed": True})
res.append(ok("recent_purchases" in ctx, "context returned after verification"))
sess2, t2 = runner("R004"); r = t2.run("verify_identity", {"confirmed": False})
res.append(ok("recent_purchases" not in r, "wrong person gets no history (CS15)"))
oos = [(k[1]) for k, v in s.stock.items() if k[0] == "D001" and v.available == 0][0]
r = t.run("set_order_item", {"sku_id": oos, "quantity_units": 2})
res.append(ok(not r["ok"] and r.get("in_stock_alternatives"), f"out-of-stock {oos} rejected with alternatives (CS03)"))
avail = s.stock_for("D001", "P006").available
r = t.run("set_order_item", {"sku_id": "P006", "quantity_units": avail + 5})
res.append(ok(not r["ok"] and r["available_units"] == avail, f"over-stock rejected, {avail} offered (CS13)"))
res.append(ok(not t.run("set_order_item", {"sku_id": "P001", "quantity_units": 2.5})["ok"], "fractional qty rejected"))
t.run("set_order_item", {"sku_id": "P001", "quantity_units": 10})
t.run("set_order_item", {"sku_id": "P001", "quantity_units": 15})
res.append(ok(sess.order["P001"] == 15, "quantity change replaces, not adds (CS04)"))
res.append(ok(not t.run("confirm_order", {"retailer_confirmation": "yes"})["ok"], "cannot confirm without read-back"))
t.run("get_order_summary", {})
t.run("set_order_item", {"sku_id": "P002", "quantity_units": 4})
res.append(ok(not t.run("confirm_order", {"retailer_confirmation": "yes"})["ok"], "cannot confirm after change without fresh read-back (CS17)"))
summ = t.run("get_order_summary", {})
res.append(ok(summ["order_value_inr"] == 15 * 176 + 4 * 84, f"order value uses billing price: {summ['order_value_inr']}"))
before = s.stock_for("D001", "P001").available
c = t.run("confirm_order", {"retailer_confirmation": "haan confirm"})
res.append(ok(c["ok"] and s.stock_for("D001", "P001").available == before - 15, f"confirmed {c.get('order_id')} and stock allocated"))
res.append(ok(t.run("end_call", {"outcome": "order_placed", "summary": ""})["ok"], "end_call ok after order"))
sess3, t3 = runner("R005"); t3.run("verify_identity", {"confirmed": True})
res.append(ok(not t3.run("end_call", {"outcome": "order_placed", "summary": "x"})["ok"], "cannot claim order_placed without order"))
print(f"\n{sum(res)}/{len(res)} passed")
