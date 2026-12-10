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

# Call-back requests and draft orders (fixes after the browser test)
import datetime as _dt  # noqa: E402
from app.understanding import asks_callback, callback_time  # noqa: E402
res.append(ok(asks_callback("अभी मैं busy हूँ, शाम 6 बजे call करना") and not asks_callback("busy hoon, jaldi bolo")
              and not asks_callback("Mujhe dobara call mat karna"), "call-back request told apart from 'busy, be quick' and 'don't call'"))
res.append(ok(callback_time("Shaam 6 baje ke baad call karna", _dt.datetime(2026, 12, 10, 11, 0)) == "2026-12-10 18:00",
              "'shaam 6 baje' = today 18:00"))
sess6, t6 = runner("R003"); sess6.identity_verified = True
sess6.transcript = [{"role": "agent", "text": "कितना order?"}, {"role": "retailer", "text": "Parachute 500 ml ke 10"}]
t6.run("set_order_items", {"items": [{"sku_id": "P001", "quantity_units": 10}]})
first = t6.run("end_call", {"outcome": "no_order", "summary": "x"})
res.append(ok(not first["ok"] and not sess6.ended, "agent can't hang up on a draft order without asking place-or-cancel"))
res.append(ok(t6.run("end_call", {"outcome": "no_order", "summary": "x"})["ok"] and sess6.ended, "after asking once, it can end"))
sess7, t7 = runner("R003"); sess7.identity_verified = True
t7.run("set_order_items", {"items": [{"sku_id": "P001", "quantity_units": 10}]})
sess7.transcript.append({"role": "retailer", "text": "(hung up)"})
res.append(ok(t7.run("end_call", {"outcome": "no_order", "summary": "x"})["ok"], "a retailer hang-up always ends the call"))
from app.agent import Agent  # noqa: E402
ag = Agent.__new__(Agent); ag.s, ag.store = CallSession(retailer=s.retailer("R003"), language="Hindi"), s
ag.tools = ToolRunner(s, ag.s)
ag.no_reply()
res.append(ok(not ag.s.ended, "no reply once: asks 'can you hear me?' and keeps the call open"))
ag.no_reply()
res.append(ok(ag.s.ended and ag.s.outcome == "callback_scheduled" and any(e["type"] == "callback" for e in ag.s.events),
              "no reply twice: call-back booked and the call ends"))
from app.recommender import call_priority  # noqa: E402
pr = call_priority(s, s.retailer("R003"))  # R003 placed an order earlier in this test run
res.append(ok(pr["decision"] == "wait" and "ordered today" in pr["reason"], f"plan counts today's order: {pr['reason']}"))
ctx3 = runner("R003")[1].retailer_context()
res.append(ok(ctx3.get("last_order_with_us", {}).get("when") == "today", "agent is told today's order is 'last time'"))
ag.s.transcript = [{"role": "agent", "text": "नमस्ते जी! मैं Marico से बोल रही हूँ।"}]
res.append(ok(ag._drop_repeated_greeting("नमस्ते Anand ji. पिछली बार आपने 15 pieces लिए थे।").startswith("Anand ji."),
              "no second namaste after the greeting"))
from app.understanding import is_affirmative  # noqa: E402
res.append(ok(all(is_affirmative(x) for x in ["అవునండి", "అలాగే", "ఓకే చేయండి", "అవును, ఇంకేమీ లేదు", "avunandi"])
              and not any(is_affirmative(x) for x in ["వద్దు", "ఇంకేమీ లేదు", "haan par abhi mat karo"]),
              "Telugu yes/no understood at the place-order question"))
from app.languages import for_speech  # noqa: E402
res.append(ok(for_speech("Parachute 1 litre 10 పీసులు", "Telugu") == "Parachute ఒక లీటరు, 10 పీసులు"
              and for_speech("Saffola Gold 1 litre", "Hindi") == "Saffola Gold 1 litre",
              "Telugu voice gets '1 litre' in Telugu words (was read as 'one hour'); screen text unchanged"))
from app.languages import fix_script  # noqa: E402
from app.understanding import mentions_quantity, named_products  # noqa: E402
res.append(ok(fix_script("ನಮస్తే ਜੀ! ಒಂದು چھوٹا suggestion", "Kannada") == "ನಮಸ್ತೇ ಜೀ! ಒಂದು suggestion"
              and fix_script("हां जी", "Hindi") == "हां जी", "letters from another script are fixed (not in Hindi)"))
cases = [("Telugu", "పారాచూట్ 500 ml పన్నెండు పీసులు"), ("Tamil", "பாராசூட் 500 ml பன்னிரண்டு"),
         ("Malayalam", "പാരച്യൂട്ട് 500 ml പന്ത്രണ്ട്"), ("Marathi", "पॅराशूट 500 ml दहा"),
         ("Gujarati", "પેરાશૂટ 500 ml બાર પીસ"), ("Bengali", "প্যারাসুট 500 ml বারো পিস")]
res.append(ok(all(mentions_quantity(t, lang) and "P001" in named_products(t, s.products) for lang, t in cases)
              and not mentions_quantity("একটু বেশি পাঠান", "Bengali") and not mentions_quantity("થોડું વધારે, બરાબર છે", "Gujarati"),
              "quantity and product understood in 6 more languages; 'a bit more' is still not a number"))
ag18 = Agent.__new__(Agent); ag18.s, ag18.store = CallSession(retailer=s.retailer("R018"), language="Odia"), s
ag18.tools = ToolRunner(s, ag18.s)
res.append(ok(ag18._tidy(f"ନମସ୍କାର {s.retailer('R018').name} ଜି! ମୁଁ Marico ରୁ କହୁଛି।").startswith("ନମସ୍କାର ଜି!"),
              "a shop is never addressed as '<shop name> ji', in any script"))
from app.languages import fix_marathi  # noqa: E402
res.append(ok(fix_marathi("एक बार confirm करते: क्या मी order place करू?", "Marathi") == "एकदा confirm करते: मी order place करू?"
              and fix_marathi("क्या मैं order place कर दूँ?", "Hindi") == "क्या मैं order place कर दूँ?",
              "Hindi slips in Marathi replies are fixed; Hindi replies untouched"))
print(f"\n{sum(res)}/{len(res)} passed")
