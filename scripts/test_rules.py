"""Offline checks of the hard business rules (no LLM needed)."""
import sys; sys.path.insert(0, ".")
import tempfile, pathlib
from app import db
db.use(pathlib.Path(tempfile.mkdtemp()) / "test.db")  # throwaway database: tests never touch data/marico.db
from app.data import get_store
from app.tools import CallSession, ToolRunner

s = get_store()
def runner(rid):
    sess = CallSession(retailer=s.retailer(rid)); return sess, ToolRunner(s, sess)

ok = lambda c, m: print(("PASS " if c else "FAIL ") + m) or bool(c)
res = []
sess, t = runner("R003")
res.append(ok("error" in t.run("set_order_item", {"sku_id": "P001", "quantity_units": 5}), "no order edits before identity verified (CS15)"))
ctx = t.run("verify_identity", {"confirmed": True})
res.append(ok("past_purchases" in ctx, "context returned after verification"))
sess2, t2 = runner("R004"); r = t2.run("verify_identity", {"confirmed": False})
res.append(ok("past_purchases" not in r, "wrong person gets no history (CS15)"))
oos = [k[1] for k, (free, _) in db.all_stock().items() if k[0] == "D001" and free == 0][0]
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
before = s.stock_for("D001", "P001", exclude_call=sess.call_id).available  # this call's own view
res.append(ok(s.stock_for("D001", "P001").available == before - 15, "the 15 are held: other calls can't sell them"))
c = t.run("confirm_order", {"retailer_confirmation": "haan confirm"})
res.append(ok(c["ok"] and s.stock_for("D001", "P001").available == before - 15
              and not db.query("SELECT 1 FROM stock_holds WHERE call_id=?", (sess.call_id,)),
              f"confirmed {c.get('order_id')}: stock allocated, hold turned into the allocation"))
res.append(ok(t.run("end_call", {"outcome": "order_placed", "summary": ""})["ok"], "end_call ok after order"))
sess3, t3 = runner("R005"); t3.run("verify_identity", {"confirmed": True})
res.append(ok(not t3.run("end_call", {"outcome": "order_placed", "summary": "x"})["ok"], "cannot claim order_placed without order"))
# The AI sometimes re-sends an unchanged line after the read-back: that must not block the "yes".
sess4, t4 = runner("R039"); sess4.identity_verified = True
t4.run("set_order_items", {"items": [{"sku_id": "P001", "quantity_units": 15}]}); t4.run("get_order_summary", {})
t4.run("set_order_items", {"items": [{"sku_id": "P001", "quantity_units": 15}]})
res.append(ok(t4.run("confirm_order", {"retailer_confirmation": "haan"})["ok"], "unchanged line re-sent: read-back still valid"))
# Brief / data rule: "Saffola Gold is 1-litre packs; 10 litres = 10 units", within stock, billing price.
sess5, t5 = runner("R039"); sess5.identity_verified = True
t5.run("set_order_items", {"items": [{"sku_id": "P006", "quantity_units": 10}]})
res.append(ok(t5.run("get_order_summary", {})["order_value_inr"] == 10 * 168, "Saffola Gold 10 litres = 10 x P006 at billing price"))
# Language understanding edge cases (no AI involved)
from app.understanding import container_without_pieces, is_affirmative, named_products  # noqa: E402
res.append(ok(is_affirmative("faltu time waste mat karo, haan theek hai confirm"), "rude but clear yes = yes"))
res.append(ok(not is_affirmative("haan, par abhi mat karo"), "'yes, but not now' is not a yes"))
res.append(ok(named_products("Parachute 500 ml दहटा आৰু Saffola Gold 1 litre পাঁচটা", s.products) >= {"P001", "P006"},
              "several products in one sentence (Assamese) are all recognised"))
res.append(ok(container_without_pieces("Parachute 500 ml ke 10 box bhej do")
              and not container_without_pieces("is case mein 10 bhej do"), "boxes need a piece count; 'is case mein' is not a box"))


def turn(rid, agent_line, retailer_line, items):
    se, tr = runner(rid); se.identity_verified = True
    se.transcript = [{"role": "agent", "text": agent_line}, {"role": "retailer", "text": retailer_line}]
    return tr.run("set_order_items", {"items": items})


r = turn("R039", "इस बार Saffola Oats 500 g और Livon Serum 50 ml भी लेंगे?", "Saffola Gold 1 litre ke 10 de dijiye.",
         [{"sku_id": "P009", "quantity_units": 3}, {"sku_id": "P006", "quantity_units": 10}])
res.append(ok([x["ok"] for x in r["results"]] == [False, True], "a number for one product never adds the other suggested ones"))
r = turn("R039", "इस बार कितना order करना चाहेंगे?", "Parachute 500 ml ke 10 box bhej do", [{"sku_id": "P001", "quantity_units": 10}])
res.append(ok(not r["results"][0]["ok"], "'10 box' is not turned into 10 pieces (CS07 / surprise scenario)"))
r = turn("R039", "इस बार कितना order करना चाहेंगे?", "Pichhli baar maal kharab aaya tha, bakwas. Ab 10 Parachute 500 ml bhejo",
         [{"sku_id": "P001", "quantity_units": 10}])
res.append(ok(r["results"][0]["ok"] and "also" in r, "complaint + order in one breath: order taken, complaint flagged"))
print(f"\n{sum(res)}/{len(res)} passed")
