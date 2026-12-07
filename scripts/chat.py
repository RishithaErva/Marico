"""Text-only call in the terminal:  .venv/bin/python scripts/chat.py R003"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from app.agent import Agent  # noqa: E402
from app.data import get_store  # noqa: E402
from app.tools import CallSession  # noqa: E402

rid = sys.argv[1] if len(sys.argv) > 1 else "R003"
store = get_store()
r = store.retailer(rid)
if r.do_not_call:
    sys.exit(f"{rid} is flagged do-not-call.")
a = Agent(CallSession(retailer=r, channel="cli"))
print(f"[calling {r.name}, {r.city} - {r.language}]  (type /order, /quit)\n")
print("Agent:", a.start())
while not a.s.ended:
    t = input("You: ").strip()
    if t == "/quit":
        break
    if t == "/order":
        print(a.tools._lines(), a.s.events)
        continue
    print("Agent:", a.reply(t))
print(f"\n[ended: {a.s.outcome}, order: {a.s.confirmed_order_id}]")
