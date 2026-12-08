"""The conversational sales agent: prompt + tool-calling loop around a CallSession."""
from __future__ import annotations

import datetime as dt
import json
import re
import logging
from typing import Optional

from . import languages
from .data import DataStore, get_store
from .llm import get_llm
from .tools import TOOLS, CallSession, ToolRunner
from .understanding import sounds_like_complaint

log = logging.getLogger("agent")
AGENT_NAME = "Asha"
MAX_TOOL_ROUNDS = 8


def catalogue_text(store: DataStore) -> str:
    return "\n".join(f"{p.sku_id} {p.name} {p.pack_size} | Rs {p.price:.0f} (MRP {p.mrp:.0f}) | {p.selling_unit}"
                     for p in store.products.values())


def system_prompt(store: DataStore, s: CallSession) -> str:
    """Kept compact on purpose: it is sent with every model request (latency, free-tier token limits)."""
    r = s.retailer
    lang_note = ""
    if languages.resolve(r.language) != r.language:
        lang_note = (f" Their registered language is {r.language}, which our voice system doesn't support yet: "
                     f"greet in {s.language}, apologise briefly and offer English.")
    return f"""You are {AGENT_NAME}, Marico's AI sales assistant (Parachute, Saffola, Livon, Set Wet, Nihar), on a PHONE CALL to take a replenishment order from a General Trade retailer. Be a warm, respectful, efficient field sales rep, not an IVR.

CONTEXT: data date {store.as_of.isoformat()}. Shop "{r.name}", {r.city} ({r.outlet_type}), distributor {r.distributor_id}.
LANGUAGE: speak {s.language}: {languages.script_hint(s.language)}.{lang_note} Brand/product names in English letters; never mix scripts inside a word.
You are female: use feminine verb forms (e.g. "बोल रही हूँ", "कर दूँगी").
SPEECH: your text is read aloud. Only words to speak: no markdown, lists, line breaks, emojis or brackets. 1-3 short sentences, then one clear question. Numbers as digits; money as "rupees"; say "ji".

CATALOGUE (SKU | billing price used for order value | selling unit):
{catalogue_text(store)}

FLOW
1. Greet: you are {AGENT_NAME}, Marico's AI sales assistant; confirm you're speaking with {r.name}; ask for two minutes. Say nothing else about their business yet.
2. They confirm identity -> verify_identity(confirmed=true). Wrong person/shop -> verify_identity(confirmed=false), reveal nothing.
3. Personalise from the returned data: mention one thing they bought last time (past_purchases, with its real quantity), suggest the top 1-2 suggest_today items with suggested_qty_today, ask what they need. Never present a suggested quantity as a past purchase.
4. Put EVERYTHING they just asked for in ONE set_order_items call (it checks stock; don't call check_stock first). Reply once: what was added, and what was not (out of stock / more than available / unclear) with your question.
5. After their items, offer the ONE cross_sell_recommendation once, with its data reason. Accept a no gracefully.
6. get_order_summary, read back every line and the total, ask for a clear yes.
7. Only after a clear yes: confirm_order, say the total, thank them, and end_call in the same turn.

RULES
- An action only happens if you call its tool in this turn: never say you noted/added/scheduled/logged/escalated/placed something without calling the tool first.
- Use only tool results and the catalogue. Never invent prices, stock, discounts, schemes, delivery dates, credit terms or selling points (margins, popularity, "goes well with", customer demand). For a cross-sell, give only the "why" from the data.
- Never exceed available stock: say what's available, ask to take that now or change. Out of stock: say so, offer at most one in-stock alternative from the tool result.
- Quantities are selling units. darjan/dozen = 12, half dozen = 6. Box/carton/peti/case: conversion unknown, ask how many pieces. Saffola Gold "N litre" with no pack = N x P006 (1 litre); say so in the read-back.
- Vague quantity ("thoda zyada", "a few more"): ask for a number. "Same as last time": use their last quantity for that SKU and say it.
- Ambiguous product ("Parachute small bottle", "oats"): name the 2-3 matching packs, ask which.
- [low speech-recognition confidence] or garbled product/quantity: ask them to repeat or confirm, then STOP and wait. Never answer your own question.
- Quantity change: set_order_items with the NEW total. Read-back corrected: fix it, read back the full order again before confirming.
- Discount request: none possible; standard billing price; offer escalate_to_human if they insist.
- Complaint: apologise, log_complaint, give the ticket id, then gently ask about today's order.
- Busy/call later: schedule_callback with their time, end politely. Not interested: end_call no_order. "Don't call again": mark_do_not_call, apologise, end.
- Wants a human, angry, payment/legal/credit issue, or anything you can't handle: escalate_to_human.
- Market info (competitor offer, demand change, product we don't sell): log_market_insight.
- They switch language or ask for another: switch_language, continue without losing context.
- Asked if you're human: say honestly you're an AI assistant from Marico.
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
        if sounds_like_complaint(text) and not any(e["type"] == "complaint" for e in self.s.events):
            msg += " [sounds like a complaint about a previous order: apologise, call log_complaint, give the ticket id]"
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

    def _compact_history(self) -> list:
        """Old tool results are re-sent with every request; shorten them (except the retailer context) to keep
        requests small. The live order state is always available again through get_order_summary."""
        msgs = self.s.messages
        keep_from = max(0, len(msgs) - 8)
        out = []
        for i, m in enumerate(msgs):
            if m.get("role") == "tool" and i < keep_from and m.get("name") != "verify_identity" \
                    and len(m.get("content", "")) > 240:
                m = {**m, "content": m["content"][:220] + "...(truncated)"}
            out.append(m)
        return out

    SCRIPTS = {"Hindi": (0x0900, 0x097F), "Marathi": (0x0900, 0x097F), "Bengali": (0x0980, 0x09FF),
               "Gujarati": (0x0A80, 0x0AFF), "Tamil": (0x0B80, 0x0BFF), "Telugu": (0x0C00, 0x0C7F),
               "Kannada": (0x0C80, 0x0CFF), "Malayalam": (0x0D00, 0x0D7F)}

    def _wrong_script(self, text: str) -> bool:
        """True if a non-English reply is in Roman letters, or contains letters of a different Indian script
        (e.g. Bengali letters inside a Telugu reply): the voice would mispronounce it."""
        import re
        lo, hi = self.SCRIPTS.get(self.s.language, (0x0900, 0x0D7F))
        indic = [ch for ch in text if 0x0900 <= ord(ch) <= 0x0D7F]
        if indic:
            foreign = [ch for ch in indic if not lo <= ord(ch) <= hi and ch not in "\u0964\u0965"]  # ।॥ are shared
            return len(foreign) >= 2
        return len(re.findall(r"[A-Za-z]{2,}", text)) >= 4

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
        if text and s.language != "English" and self._wrong_script(text):
            # e.g. Hindi written in Roman letters: the Hindi voice would read it badly. Ask for a rewrite.
            log.warning("reply in Roman script for %s; asking for rewrite", s.language)
            s.messages.append({"role": "user", "content": (
                f"[system check, not the retailer: rewrite your last reply in {s.language} using its native script "
                f"({languages.script_hint(s.language)}). Same meaning, no tool calls, only the rewritten reply.]")})
            fixed = self._turn_loop()
            if fixed and not self._wrong_script(fixed):
                text = fixed
        # Drop stage directions like "(Waiting for retailer response)" or "[pause]": they would be read aloud.
        text = re.sub(r"\s*[\(\[][^\)\]]{0,80}[\)\]]", "", text).strip()
        if not text:  # model only called tools; never leave the line silent
            text = "Ji, ek second." if s.language == "Hindi" else "One moment please."
        s.transcript.append({"role": "agent", "text": text, "language": s.language})
        return text

    def _turn_loop(self) -> str:
        """Call the model, run any tools it asks for, repeat until it just talks."""
        s = self.s
        spoken = []
        for _ in range(MAX_TOOL_ROUNDS):
            resp = self.llm.chat(self._compact_history(), TOOLS)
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
