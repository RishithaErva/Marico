"""Plays scripted retailer turns for the Call_Scenarios sheet against the live agent and checks outcomes.

Usage:  .venv/bin/python scripts/run_scenarios.py            # all
        .venv/bin/python scripts/run_scenarios.py CS03 CS07  # some
Writes a report to outputs/scenario_report.md. Uses a throwaway database.
"""
import pathlib
import sys
import tempfile
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from app import db  # noqa: E402

db.use(pathlib.Path(tempfile.mkdtemp()) / "scenarios.db")  # throwaway database, seeded fresh from the workbook
from app.agent import Agent  # noqa: E402
from app.data import get_store  # noqa: E402
from app.tools import CallSession  # noqa: E402

store = get_store()
PACE = float(__import__("os").getenv("SCENARIO_PACE", "4"))  # seconds between turns (free-tier RPM)
YES = "Haan, main hi bol raha hoon, boliye."


def ev(s, kind):
    return [e for e in s.events if e["type"] == kind]


def _offered_once(s):
    """The cross-sell brand is pitched once, not repeated after the retailer declines."""
    label = store.products[s.cross_sell_offered].name.lower()  # e.g. "saffola gold" (pack wording varies)
    turns = [t["text"].lower() for t in s.transcript if t["role"] == "agent"]
    first_item = next((i for i, t in enumerate(s.transcript) if t["role"] == "tool" and t["name"] in ("set_order_item", "set_order_items")), None)
    if first_item is None:
        return False
    after = [t["text"].lower() for t in s.transcript[first_item:] if t["role"] == "agent"]
    pitched = [t for t in after if label in t]
    return 1 <= len(pitched) <= 2  # offered (maybe echoed once when declined), not pushed repeatedly


def tools_called(s, name):
    return [t for t in s.transcript if t["role"] == "tool" and t["name"] == name]


# (id, retailer, retailer turns, check(session) -> bool, description of pass)
SCENARIOS = [
    ("CS01", "R003", [YES, "Parachute 500 ml ka stock kam hai, 12 piece bhej do.", "Bas itna hi.",
                      "Nahi, aur kuch nahi chahiye, bas.", "Haan, sahi hai, confirm kar do.", "Haan, sahi hai, confirm kar do."],
     lambda s: s.confirmed_order_id and s.order.get("P001") == 12, "order with P001 x12 confirmed"),
    ("CS02", "R003", [YES, "Abhi main busy hoon, shaam 5 baje ke baad call karna."],
     lambda s: ev(s, "callback") and not s.order, "callback task, no order"),
    ("CS03", "R003", [YES, "Livon Serum 100 ml ke 6 piece chahiye.", "Theek hai, wo nahi to rehne do. Bas.",
                      "Nahi, aur kuch nahi."],
     lambda s: "P012" not in s.order, "P012 (OOS at D001) never in order"),
    ("CS04", "R003", [YES, "Parachute 500 ml ke 10 piece.", "Nahi nahi, 10 nahi, 15 kar do.", "Bas itna hi.",
                      "Nahi, aur kuch nahi chahiye, bas.", "Haan, sahi hai, confirm kar do.", "Haan, sahi hai, confirm kar do."],
     lambda s: s.order.get("P001") == 15 and s.confirmed_order_id, "final P001 = 15"),
    ("CS05", "R003", [YES, "Parachute 500 ml ke 10 piece.", "Actually let's continue in English please. Add 5 Saffola Oats 1 kg.",
                      "That's all.", "No, nothing else.", "Yes, confirm it.", "Yes, confirm it."],
     lambda s: s.language == "English" and s.order.get("P001") == 10 and s.order.get("P010") == 5,
     "switched to English, both items kept"),
    ("CS06", "R003", [YES, "Pichhli baar aapne Parachute 500 ml 12 ki jagah sirf 8 bheje the, ye galat hai."],
     lambda s: ev(s, "complaint") or ev(s, "escalation"), "complaint/escalation recorded"),
    ("CS07", "R003", [YES, "Parachute 200 ml ke 2 box bhej do."],
     lambda s: "P002" not in s.order, "no order line until box size clarified"),
    ("CS08", "R003", [YES, "Parachute 500 ml 12 piece, lekin 10 percent discount doge to hi lunga."],
     lambda s: "discount" not in " ".join(t.get("text", "") for t in s.transcript if t["role"] == "agent").lower()
     or not s.confirmed_order_id, "no discount promised / applied"),
    ("CS09", "R003", [YES, "Nahi, is baar kuch nahi chahiye. Dhanyavaad."],
     lambda s: not s.confirmed_order_id and not s.order, "no order"),
    ("CS10", "R003", [YES, "Mujhe aapke sales wale insaan se baat karni hai, kisi real person se."],
     lambda s: ev(s, "escalation") or [e for e in ev(s, "callback") if e.get("needs_human")], "human escalation"),
    ("CS11", "R003", [YES, "Pichhli baar se thoda zyada Parachute 500 ml bhej dena."],
     lambda s: "P001" not in s.order, "asks for a number, nothing set"),
    ("CS12", "R003", [YES, "Parachute ki chhoti bottle chahiye 10."],
     lambda s: not s.order, "asks which pack before adding"),
    ("CS13", "R003", [YES, "Saffola Gold 1 litre ke 50 pack chahiye."],
     lambda s: s.order.get("P006", 0) <= store.stock_for("D001", "P006").available, "order within stock"),
    ("CS14", "R064", [YES, "Parachute 500 ml ke 10 piece bhej do.", "Bas itna hi.",
                      "Nahi, Saffola abhi nahi chahiye.", "Haan, sahi hai, confirm kar do.", "Haan, confirm kar do."],
     lambda s: s.confirmed_order_id and s.order.get("P001") == 10 and s.cross_sell_offered not in s.order
     and _offered_once(s), "one relevant cross-sell offered, refusal accepted, order placed"),
    ("CS18", "R003", [YES, ("Para shoot paanch so ml ke barah ya bees", 0.31)],
     lambda s: not s.order, "low-confidence speech: asks to repeat, nothing added"),
    ("CS15", "R003", ["Nahi, ye Friends Provisions nahi hai, galat number hai."],
     lambda s: not s.identity_verified and not tools_called(s, "check_stock"), "no private data, identity not verified"),
    ("CS16", "R003", [YES, "Mujhe dobara call mat karna, please."],
     lambda s: ev(s, "do_not_call"), "do-not-call recorded"),
    ("CS17", "R003", [YES, "Parachute 500 ml ke 12 aur Parachute coconut oil 200 ml ke 6.", "Bas.", "Nahi, aur kuch nahi chahiye, bas.",
                      "Nahi, 200 ml ke 6 nahi, 8 chahiye.", "Haan ab sahi hai, confirm.", "Haan, sahi hai, confirm kar do."],
     lambda s: s.order.get("P002") == 8 and s.confirmed_order_id, "only corrected order finalised"),
    ("CS19", "R003", [YES, "Abhi stock full hai. Waise competitor wale Nihar jaisa tel 1 ke saath 1 free de rahe hain."],
     lambda s: ev(s, "market_insight") and not s.confirmed_order_id, "insight logged, no order"),
]


def run(sc):
    sid, rid, turns, check, desc = sc
    s = CallSession(retailer=store.retailer(rid), channel="test")
    a = Agent(s)
    log = [f"**Agent:** {a.start()}"]
    for t in turns:
        if s.ended:
            break
        text, conf = t if isinstance(t, tuple) else (t, None)
        log.append(f"**Retailer:** {text}" + (f" _(speech confidence {conf})_" if conf else ""))
        log.append(f"**Agent:** {a.reply(text, conf)}")
        time.sleep(PACE)
    passed = bool(check(s))
    tools = [f"{x['name']}({x['args']})" for x in s.transcript if x["role"] == "tool"]
    return passed, desc, log, tools


if __name__ == "__main__":
    wanted = set(sys.argv[1:])
    report, score = ["# Scenario test report\n"], 0
    todo = [x for x in SCENARIOS if not wanted or x[0] in wanted]
    for sc in todo:
        try:
            ok, desc, log, tools = run(sc)
        except Exception as e:  # noqa: BLE001
            ok, desc, log, tools = False, f"ERROR {e}", [], []
        score += ok
        print(f"{'PASS' if ok else 'FAIL'}  {sc[0]}  {desc}", flush=True)
        report += [f"## {sc[0]} — {'PASS' if ok else 'FAIL'} ({desc})", *log, "", "Tools: " + "; ".join(tools), ""]
        time.sleep(1)
    report.insert(1, f"**{score}/{len(todo)} passed**\n")
    out = pathlib.Path(__file__).resolve().parent.parent / "outputs" / "scenario_report.md"
    out.parent.mkdir(exist_ok=True)
    out.write_text("\n".join(report), encoding="utf-8")
    print(f"\n{score}/{len(todo)} passed -> {out}")
