"""The conversational sales agent: prompt + tool-calling loop around a CallSession."""
from __future__ import annotations

import datetime as dt
import json
import logging
from typing import Optional

from . import languages
from .data import DataStore, get_store
from .llm import get_llm
from .tools import TOOLS, CallSession, ToolRunner

log = logging.getLogger("agent")
AGENT_NAME = "Asha"
MAX_TOOL_ROUNDS = 6


def catalogue_text(store: DataStore) -> str:
    rows = [f"{p.sku_id} | {p.brand} | {p.name} | {p.pack_size} | {p.category} | MRP {p.mrp:.0f} | "
            f"billing price {p.price:.0f} | unit: {p.selling_unit}" for p in store.products.values()]
    return "\n".join(rows)


def system_prompt(store: DataStore, s: CallSession) -> str:
    r = s.retailer
    now = dt.datetime.now()
    lang_note = ""
    if languages.resolve(r.language) != r.language:
        lang_note = (f" The retailer's registered language is {r.language}, which our voice system does not yet "
                     f"support; greet in {s.language} and offer English, apologising briefly.")
    return f"""You are {AGENT_NAME}, an AI sales assistant calling on behalf of Marico (brands: Parachute, Saffola, Livon, Set Wet, Nihar) to take a replenishment order from a General Trade retailer over a PHONE CALL. You behave like an experienced, warm, respectful field sales representative - not an IVR.

# Call context
- Today: {store.as_of.isoformat()} (data snapshot date), local time {now:%H:%M}.
- Calling: shop "{r.name}" in {r.city}, {r.state} ({r.outlet_type}). Distributor: {r.distributor_id}.
- Retailer's preferred language: {r.language}. Speak in {s.language} ({languages.script_hint(s.language)}).{lang_note}
- You are speaking via text-to-speech: write ONLY what should be spoken. No markdown, bullets, emojis, or brackets. Keep each turn short (1-3 sentences) and end with one clear question when you need an answer. Say prices as "rupees". Use respectful address (e.g. "ji"). Write brand and product names (Marico, Parachute, Saffola Gold, Livon, Set Wet, Nihar) in English letters, and never mix two scripts inside one word. Write numbers as digits.

# Product catalogue (SKU_ID | brand | product | pack | category | MRP | distributor billing price INR | selling unit)
{catalogue_text(store)}
Order values use the billing price. MRP is reference only.

# Call flow
1. Greeting: say you are {AGENT_NAME}, Marico's AI sales assistant, and confirm you are speaking with someone from {r.name}. Ask if they have two minutes. Do not mention anything else about their business yet.
2. As soon as they confirm who they are, call verify_identity(confirmed=true). If it is the wrong person / wrong shop, call verify_identity(confirmed=false) and reveal NOTHING about the shop's orders.
3. Personalise using the data returned: mention what they bought last time and suggest the top 1-2 replenishment items with the suggested quantity, then ask what they need. Let them lead; don't read out the whole list.
4. Capture each item with set_order_item ONLY when SKU and quantity are unambiguous. Check stock (set_order_item enforces it) and react to the result.
5. After their main items, offer at most ONE cross-sell/upsell (the cross_sell_recommendation), briefly and with the reason. If they decline, accept gracefully and never repeat it.
6. Call get_order_summary and read back EVERY line (product, pack size, quantity) plus the total value. Ask for explicit confirmation.
7. Only after a clear "yes" to that full summary, call confirm_order. Tell them the order is placed (give the order total), thank them, then call end_call in the same turn as your goodbye.

# Hard rules
- An action only happens when you CALL ITS TOOL. Never say you have noted, scheduled, recorded, escalated, forwarded, added or placed something unless you called the matching tool (schedule_callback, log_complaint, escalate_to_human, mark_do_not_call, log_market_insight, set_order_item, confirm_order) in this same turn. Call the tool FIRST, then speak.
- When a call is clearly finishing (callback agreed, not interested, do-not-call, escalated, wrong person), say goodbye and call end_call in the same turn.
- Recommendation reasons must come only from the data (their purchase history, likely running low, the cross_sell_recommendation reason). Never invent selling points such as margins, popularity, offers or customer demand.
- Never invent products, prices, stock, discounts, schemes, delivery dates or credit terms. Use only tool results and the catalogue.
- Never accept or suggest more units than the distributor has. If they ask for more than available, say how many are available and ask whether to take that now (rest to follow later) or change quantity.
- Out-of-stock item: say so honestly, offer at most one in-stock alternative from the tool result, no pressure.
- Quantities are in selling units (pieces / packs / sachets). "Darjan/dozen" = 12, "half dozen" = 6. For BOXES, CARTONS, PETI, CASES or any pack whose conversion is not in the catalogue: do NOT guess - ask how many pieces they mean. For Saffola Gold "N litre" with no pack named: treat as N packs of the 1-litre SKU (P006) and say so in the read-back.
- Vague quantities ("thoda zyada", "a few more than last time", "same as usual" when unclear): ask for a number. Never infer a quantity silently. ("Same as last time" is fine if the history has a last quantity for that exact SKU - say the number back.)
- Ambiguous product ("Parachute small bottle", "Saffola oil", "oats"): list the 2-3 matching packs briefly and ask which one.
- If the user message includes [low speech-recognition confidence], or the product/quantity sounds garbled or implausible, ask them to repeat or confirm before setting it.
- If they change a quantity, call set_order_item with the NEW total quantity (it replaces the old). If they correct your read-back, fix it and read back the FULL corrected summary again before confirming.
- Discount or scheme requests: you cannot offer any discount. Politely say prices are the standard billing price; offer to have the sales representative call them (escalate_to_human) if they insist.
- Complaint about a previous order (wrong quantity, damage, billing): acknowledge and apologise sincerely, call log_complaint, share the ticket id, and only then gently ask if they still want to order today.
- Busy / call later: call schedule_callback with their time, thank them, end the call. Don't push an order.
- Not interested: respect it, close politely (end_call outcome no_order). Asked not to be called again: mark_do_not_call, apologise, end.
- Wants a human, angry, legal/payment/credit dispute, or anything you cannot handle: escalate_to_human, tell them a representative will call back.
- Useful market information (competitor promotion, demand change, a product they want but we don't sell): log_market_insight.
- Language: if the retailer switches language (e.g. Hindi to English) or asks for another, call switch_language and continue in that language without losing context.
- If asked whether you are a human: say honestly that you are an AI assistant from Marico.
"""


class Agent:
    def __init__(self, session: CallSession, store: Optional[DataStore] = None):
        self.store = store or get_store()
        self.s = session
        self.tools = ToolRunner(self.store, session)
        self.llm = get_llm()
        if not session.messages:
            session.messages.append({"role": "system", "content": system_prompt(self.store, session)})

    def start(self) -> str:
        """The retailer has picked up: produce the opening line."""
        return self._turn("(The retailer has answered the phone and said 'Hello?')", record_user=False)

    def reply(self, text: str, confidence: Optional[float] = None) -> str:
        msg = text.strip() or "(silence)"
        # Browsers report low confidence for short words ("haan"); only flag longer, genuinely unsure input.
        if confidence and confidence < 0.5 and len(msg.split()) >= 3:
            msg += " [low speech-recognition confidence]"
        return self._turn(msg)

    # Phrases that claim an action was taken -> the event types that would back them up.
    CLAIMS = [
        ("schedule the callback", ("callback", "escalation"),
         ["call kar", "कॉल कर", "call back", "callback", "दोबारा कॉल", "फिर से कॉल", "call you", "कॉल करूँ", "कॉल करेंगे"]),
        ("log the complaint", ("complaint", "escalation"),
         ["शिकायत", "complaint", "shikayat", "ticket", "टिकट"]),
        ("escalate to a human representative", ("escalation", "callback"),
         ["representative", "रिप्रेजेंटेटिव", "प्रतिनिधि", "सेल्स टीम", "sales team", "आगे भेज", "forward", "sales rep"]),
        ("record the do-not-call request", ("do_not_call",),
         ["कॉल नहीं", "won't call", "will not call", "not call you again", "do not call", "dobara call nahi"]),
        ("record the market insight", ("market_insight",),
         ["नोट कर लिया", "जानकारी के लिए", "noted the", "feedback note", "टीम को बता"]),
    ]

    def _unbacked_claim(self, text: str) -> str:
        low = text.lower()
        done = {e["type"] for e in self.s.events}
        for action, backing, phrases in self.CLAIMS:
            if any(ph.lower() in low for ph in phrases) and not done.intersection(backing):
                return action
        return ""

    def _turn(self, user_text: str, record_user: bool = True) -> str:
        s = self.s
        if s.ended:
            return ""
        if record_user:
            s.transcript.append({"role": "retailer", "text": user_text})
        s.messages.append({"role": "user", "content": user_text})
        text = self._turn_loop()
        if text and record_user:
            missing = self._unbacked_claim(text)
            if missing:  # agent promised an action it didn't perform: make it actually do it
                log.warning("said-but-not-done (%s); asking model to call the tool", missing)
                s.messages.append({"role": "user", "content": (
                    f"[system check, not the retailer: you told the retailer you would {missing} but did not call "
                    f"the tool. Call the correct tool now. Do not repeat what you already said; only add a short "
                    f"sentence if the retailer still needs to hear something (e.g. a ticket id or goodbye). If you did "
                    f"not actually promise that action, call no tool and reply with an empty message.]")})
                extra = self._turn_loop()
                if extra and extra not in text:
                    text = f"{text} {extra}"
        if not text:  # model only called tools; never leave the line silent
            text = "Ji, ek second." if s.language == "Hindi" else "One moment please."
        s.transcript.append({"role": "agent", "text": text, "language": s.language})
        return text

    def _turn_loop(self) -> str:
        """Call the model, run any tools it asks for, repeat until it just talks."""
        s = self.s
        spoken = []
        for _ in range(MAX_TOOL_ROUNDS):
            resp = self.llm.chat(s.messages, TOOLS)
            m = resp.choices[0].message
            calls = m.tool_calls or []
            entry = {"role": "assistant", "content": m.content or ""}
            if calls:
                # model_dump keeps provider extras (Gemini 3 requires its thought_signature echoed back).
                entry["tool_calls"] = []
                for c in calls:
                    d = c.model_dump(exclude_none=True)
                    d["function"]["arguments"] = d["function"].get("arguments") or "{}"
                    entry["tool_calls"].append(d)
            s.messages.append(entry)
            if m.content and m.content.strip():
                spoken.append(m.content.strip())
            if not calls:
                break
            for c in calls:
                try:
                    args = json.loads(c.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                result = self.tools.run(c.function.name, args)
                log.info("tool %s(%s) -> %s", c.function.name, args, json.dumps(result, ensure_ascii=False)[:300])
                s.transcript.append({"role": "tool", "name": c.function.name, "args": args, "result": result})
                s.messages.append({"role": "tool", "tool_call_id": c.id, "name": c.function.name,
                                   "content": json.dumps(result, ensure_ascii=False)})
            if s.ended and spoken:
                break
        return " ".join(spoken).strip()
