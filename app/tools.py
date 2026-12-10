"""Call session state + the tools the LLM may call.

Every rule that must never be violated (stock limits, valid SKUs, integer quantities,
no order without read-back + explicit confirmation, no private data before identity
is verified, no calls to do-not-call retailers) is enforced HERE in code, not in the prompt.
"""
from __future__ import annotations

import datetime as dt
import re
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from . import db, languages, records
from .data import DataStore, Retailer
from .recommender import alternatives, cross_sell, replenishment
from .understanding import (ambiguous_for, asks_same_as_last, container_without_pieces, is_affirmative, matching_skus,
                            mentions_quantity, named_products, sounds_like_complaint)


@dataclass
class CallSession:
    retailer: Retailer
    channel: str = "web"
    call_id: str = field(default_factory=lambda: "CALL-" + uuid.uuid4().hex[:8].upper())
    started_at: str = field(default_factory=lambda: dt.datetime.now().isoformat(timespec="seconds"))
    language: str = ""
    identity_verified: bool = False
    order: Dict[str, int] = field(default_factory=dict)  # sku -> qty
    order_version: int = 0
    readback_version: int = -1
    confirmed_order_id: Optional[str] = None
    cross_sell_offered: Optional[str] = None
    cross_sell_nudged: bool = False
    events: List[dict] = field(default_factory=list)  # callbacks, complaints, escalations...
    transcript: List[dict] = field(default_factory=list)
    ended: bool = False
    outcome: Optional[str] = None
    messages: List[dict] = field(default_factory=list)  # LLM conversation

    def __post_init__(self):
        self.language = self.language or languages.resolve(self.retailer.language)

    def log(self, kind: str, **data) -> dict:
        rec = {"id": f"{kind.upper()[:4]}-{uuid.uuid4().hex[:6].upper()}", "type": kind,
               "created_at": dt.datetime.now().isoformat(timespec="seconds"), "call_id": self.call_id,
               "retailer_id": self.retailer.retailer_id, "retailer_name": self.retailer.name,
               "distributor_id": self.retailer.distributor_id, **data}
        self.events.append(rec)
        records.append("tasks", rec)
        return rec


# ---------------------------------------------------------------------------------------------
# Tool schemas (OpenAI function-calling format; works with Gemini / Groq / OpenAI compatible APIs)
# ---------------------------------------------------------------------------------------------
def _fn(name, desc, props=None, required=None):
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": props or {}, "required": required or []}}}


TOOLS = [
    _fn("verify_identity", "Call when the person confirms or denies being the named retailer. Returns history and "
        "recommendations only if confirmed=true.",
        {"confirmed": {"type": "boolean"}, "note": {"type": "string"}}, ["confirmed"]),
    _fn("check_stock", "Stock and price for SKUs, with in-stock alternatives. Only when the retailer asks about "
        "availability or price.", {"sku_ids": {"type": "array", "items": {"type": "string"}}}, ["sku_ids"]),
    _fn("set_order_items", "Add/change ALL items just mentioned in ONE call. quantity_units in selling units REPLACES "
        "the previous quantity; 0 removes. Each item is validated (stock, SKU, quantity): read each result.",
        {"items": {"type": "array", "items": {"type": "object", "properties": {
            "sku_id": {"type": "string"}, "quantity_units": {"type": "integer"}},
            "required": ["sku_id", "quantity_units"]}}}, ["items"]),
    _fn("get_order_summary", "Current order lines and total, to read back in full before confirm_order."),
    _fn("confirm_order", "Place the order, only after a clear yes to the full read-back.",
        {"retailer_confirmation": {"type": "string"}}, ["retailer_confirmation"]),
    _fn("schedule_callback", "Record a callback request and set a reminder.",
        {"when": {"type": "string", "description": "Their words, e.g. 'shaam 5 baje ke baad'"},
         "call_at": {"type": "string", "description": "When to call back as local time 'YYYY-MM-DD HH:MM', worked "
                     "out from their words and the current time. Empty if they gave no time."},
         "reason": {"type": "string"}, "needs_human": {"type": "boolean"}},
        ["when", "reason"]),
    _fn("log_complaint", "Record a complaint about a previous order or service.",
        {"details": {"type": "string"}, "category": {"type": "string", "enum": [
            "wrong_quantity", "wrong_product", "damaged", "delivery_delay", "billing", "other"]}},
        ["details", "category"]),
    _fn("escalate_to_human", "Hand over to a human sales representative.",
        {"reason": {"type": "string"}, "urgency": {"type": "string", "enum": ["normal", "high"]}}, ["reason"]),
    _fn("mark_do_not_call", "Retailer asked not to be called again.", {"reason": {"type": "string"}}, ["reason"]),
    _fn("log_market_insight", "Record market intelligence.", {"insight": {"type": "string"}}, ["insight"]),
    _fn("switch_language", "Change the spoken language.",
        {"language": {"type": "string", "enum": list(languages.LANGUAGES)}}, ["language"]),
    _fn("end_call", "End the call (with your goodbye).",
        {"outcome": {"type": "string", "enum": ["order_placed", "no_order", "callback_scheduled", "escalated",
                                                 "wrong_person", "do_not_call", "complaint_logged"]},
         "summary": {"type": "string"}}, ["outcome", "summary"]),
]


# ---------------------------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------------------------
class ToolRunner:
    def __init__(self, store: DataStore, session: CallSession):
        self.store, self.s = store, session

    def run(self, name: str, args: dict) -> dict:
        fn = getattr(self, "t_" + name, None)
        if not fn:
            return {"error": f"unknown tool {name}"}
        try:
            return fn(**(args or {}))
        except TypeError as e:
            return {"error": f"bad arguments: {e}"}

    def _retailer_said(self, n: int = 1) -> str:
        said = [t["text"] for t in self.s.transcript if t["role"] == "retailer"]
        return " ".join(said[-n:])

    # -- identity & context ---------------------------------------------------------------
    def retailer_context(self) -> dict:
        r = self.s.retailer
        hist = sorted(self.store.history.get(r.retailer_id, []), key=lambda h: h.days_since)
        recs = replenishment(self.store, r)
        xs = cross_sell(self.store, r, exclude={x.sku_id for x in recs})
        self.s.cross_sell_offered = xs.sku_id if xs else None
        P = self.store.products
        memory = records.last_contact(r.retailer_id, exclude_call=self.s.call_id)
        # An order placed through this system is newer than the workbook's history: it is "last time".
        placed_at, placed = records.last_order(r.retailer_id)
        recent = {}
        if placed:
            try:
                ago = max(0, (dt.datetime.now() - dt.datetime.fromisoformat(placed_at)).days)
            except ValueError:
                ago = 0
            when = "today" if ago == 0 else f"{ago} days ago"
            recent = {"when": when, "items": [f"{P[sku].label}: {q} pieces" for sku, q in placed.items() if sku in P]}
            hist = [h for h in hist if h.sku_id not in placed]
        return {  # compact on purpose: this stays in the conversation for the rest of the call
            **({"previous_contact": memory} if memory else {}),
            # The newest order of all (taken on our own call): this is what "last time" means.
            **({"last_order_with_us": recent} if recent else {}),
            "shop": {"cycle_days": r.purchase_frequency_days, "typical_order_rs": r.typical_order_value,
                     "preferred_brands": r.preferred_brands},
            # With a newer order on our call these are older: don't let the model call them "last time".
            ("older_purchases" if recent else "past_purchases"): [
                f"{h.sku_id} {P[h.sku_id].label}: bought {h.last_qty} {'earlier' if recent else 'last time'}, "
                f"{h.days_since} days ago, ~{h.avg_monthly_qty}/month" for h in hist],
            # Products only, no quantities: a rep asks "would you like to try X?", then "how many?". The shop decides.
            "suggest_today": [{"sku_id": x.sku_id, "product": x.label, "why": x.reason}
                              for x in recs if x.available_stock > 0],
            "cross_sell": ({"sku_id": xs.sku_id, "product": xs.label, "why": xs.reason} if xs else None),
        }

    def t_verify_identity(self, confirmed: bool, note: str = "") -> dict:
        # Only the retailer's own answer can verify them: not the greeting, not the model's assumption.
        if self.s.messages and not any(t["role"] == "retailer" for t in self.s.transcript):
            return {"ok": False, "error": "The retailer has not answered your question yet. Nothing verified. "
                    "Ask if you're speaking with the shop, then wait for their reply."}
        if not confirmed:
            self.s.identity_verified = False
            self.s.log("wrong_contact", note=note or "person answering is not the registered retailer")
            return {"ok": True, "instruction": "Do NOT disclose any order history, prices agreed or business details. "
                    "Politely ask if the owner is available or when to call back; otherwise apologise and end_call(outcome='wrong_person')."}
        self.s.identity_verified = True
        return {"ok": True, **self.retailer_context(),
                "say_next": "Start with 'ji' + how you address them. If previous_contact shows something open (a "
                            "callback they asked for, a complaint), acknowledge it in a few words first. Then personalise "
                            "(required): what they bought last time. If last_order_with_us is present, it IS last time: say its "
                            "items with quantities and when (Hindi, today: 'आज ही आपने Set Wet Deodorant 150 ml के 109 pieces "
                            "order किए थे।'), not older_purchases; if it was today, ask if they need anything more. "
                            "Otherwise use 1-2 past_purchases with real "
                            "quantities (the brand they just mentioned, if any). Then ask how much they'd like to order this time. "
                            "Max 2 short sentences + the question."}

    def _need_identity(self) -> Optional[dict]:
        if not self.s.identity_verified:
            return {"error": "Identity not verified yet. Confirm you are speaking with the retailer first (verify_identity)."}
        return None

    # -- catalogue & stock ----------------------------------------------------------------
    def t_check_stock(self, sku_ids: List[str]) -> dict:
        out = []
        for sku in sku_ids:
            p = self.store.product(sku)
            if not p:
                out.append({"sku_id": sku, "error": "unknown SKU"})
                continue
            st = self.store.stock_for(self.s.retailer.distributor_id, p.sku_id, exclude_call=self.s.call_id)
            item = {"sku_id": p.sku_id, "product": p.label, "unit_price_inr": p.price, "mrp_inr": p.mrp,
                    "selling_unit": p.selling_unit, "available_units": st.available, "status": st.status}
            if st.available <= 0:
                item["in_stock_alternatives"] = alternatives(self.store, self.s.retailer.distributor_id, p.sku_id)
            out.append(item)
        return {"distributor_id": self.s.retailer.distributor_id, "items": out}

    # -- order state ------------------------------------------------------------------------
    def t_set_order_item(self, sku_id: str, quantity_units) -> dict:
        if (e := self._need_identity()):
            return e
        p = self.store.product(str(sku_id))
        if not p:
            return {"ok": False, "error": f"Unknown SKU '{sku_id}'. Use a SKU_ID from the catalogue."}
        try:
            qty = int(quantity_units)
            if qty != float(quantity_units):
                raise ValueError
        except (TypeError, ValueError):
            return {"ok": False, "error": "Quantity must be a whole number of selling units."}
        if qty < 0:
            return {"ok": False, "error": "Quantity cannot be negative."}
        if qty == 0:
            removed = self.s.order.pop(p.sku_id, None)
            if removed:  # only a real change invalidates the read-back
                self.s.order_version += 1
            db.release_holds(self.s.call_id, p.sku_id)  # give the stock back to other live calls
            return {"ok": True, "removed": p.label if removed else None, "order": self._lines()}
        st = self.store.stock_for(self.s.retailer.distributor_id, p.sku_id, exclude_call=self.s.call_id)
        if st.available <= 0:
            return {"ok": False, "error": f"{p.label} is out of stock at the distributor; NOT added.",
                    "in_stock_alternatives": alternatives(self.store, self.s.retailer.distributor_id, p.sku_id)}
        if qty > st.available:
            return self._short(p, st.available, st.held_by_others)
        if qty < p.moq:
            return {"ok": False, "error": f"Minimum order is {p.moq} units."}
        # Guardrails on what the retailer actually said (not what the model thinks they said).
        recent = self._retailer_said(2)
        agent_lines = [t["text"] for t in self.s.transcript if t["role"] == "agent"]
        proposed = bool(agent_lines) and bool(re.search(r"\d", agent_lines[-1]))  # agent's last line suggested quantities
        accepted = proposed and is_affirmative(self._retailer_said(1))
        if self.s.transcript and not mentions_quantity(recent, self.s.language) and not accepted \
                and self.s.order.get(p.sku_id) != qty:
            return {"ok": False, "error": "The retailer has not stated a quantity (e.g. 'thoda zyada', 'a few more'). "
                    "NOT added. Ask them for the exact number of pieces/packs."}
        if self.s.transcript and container_without_pieces(self._retailer_said(1)):
            return {"ok": False, "error": "The retailer gave the quantity in boxes/cartons/peti. Our data has no "
                    "box-to-piece conversion, so it can't be guessed; NOT added. Ask how many pieces (or how many "
                    "pieces are in one box)."}
        # A short reference ("Saffola Gold 13 hi") is not ambiguous if the agent just named this exact product.
        just_named = bool(agent_lines) and p.label.lower() in agent_lines[-1].lower()
        # The PRODUCT must come from the retailer too: they named it, or they answered the agent's mention of it
        # without naming something else ("haan, 3 bhej dena"), or asked for "same as last time". A number for
        # one product ("Saffola Gold ke 10") must never add the other products the agent had suggested.
        last = self._retailer_said(1)
        named_by_retailer = p.sku_id in named_products(recent, self.store.products)
        answered_agent = (just_named or p.name.lower() in (agent_lines[-1].lower() if agent_lines else "")) \
            and not matching_skus(last, self.store.products)
        if self.s.transcript and not (named_by_retailer or answered_agent or asks_same_as_last(recent)
                                      or p.sku_id in self.s.order):
            return {"ok": False, "error": f"The retailer did not ask for {p.label}; NOT added. Add only products they "
                    "named or clearly agreed to. If you suggested it, ask about it separately."}
        options = [] if just_named else ambiguous_for(self._retailer_said(1), p.sku_id, self.store.products)
        if options:
            hist = {h.sku_id for h in self.store.history.get(self.s.retailer.retailer_id, [])}
            usual = [o for o in options if o in hist]
            return {"ok": False, "error": "The retailer's words match several products; NOT added. Ask which one "
                    "(brief list) before adding." + (f" They usually buy {self.store.products[usual[0]].label}: "
                    f"you may suggest it, but they must confirm." if len(usual) == 1 else ""),
                    "options": [self.store.products[o].label for o in options]}
        # Hold the stock for this call (atomic across calls and servers), so another shop of the same
        # distributor can't be promised the same units while this order is still being taken.
        hold = db.hold_stock(self.s.call_id, self.s.retailer.distributor_id, p.sku_id, qty)
        if not hold["ok"]:  # someone else took it between the check above and now
            return self._short(p, hold["free"], hold["held_by_others"])
        previous = self.s.order.get(p.sku_id)
        self.s.order[p.sku_id] = qty
        if previous != qty:  # re-sending an unchanged line is not a change (the read-back stays valid)
            self.s.order_version += 1
        out = {"ok": True, "set": {"sku_id": p.sku_id, "product": p.label, "quantity_units": qty,
                                   "selling_unit": p.selling_unit, "previous_quantity": previous},
               "order": self._lines()}
        xs = self.s.cross_sell_offered
        if xs and xs not in self.s.order and not self.s.cross_sell_nudged:
            out["next_step"] = (f"When they finish their own items, offer the cross-sell "
                                f"{self.store.products[xs].label} once, before reading the order back.")
        elif xs and xs in self.s.order and not self.s.cross_sell_nudged:
            out["next_step"] = (f"The cross-sell item {self.store.products[xs].label} is already in their order: do "
                                f"NOT offer it. Ask if they need anything else, then read the order back.")
        return out

    def _short(self, p, free: int, held_by_others: int) -> dict:
        if free <= 0:
            return {"ok": False, "error": f"{p.label} is not available right now" + (
                " (the remaining stock is being ordered by other shops at this moment)" if held_by_others else "")
                + "; NOT added. Say so briefly (never name other shops) and offer an in-stock alternative.",
                "in_stock_alternatives": alternatives(self.store, self.s.retailer.distributor_id, p.sku_id)}
        return {"ok": False, "error": f"Only {free} units of {p.label} available right now; NOT added. "
                f"Ask if they want {free} now (rest can follow later) or a different quantity."
                + (" Other orders are being placed for this item at the moment, so don't promise more; never "
                   "name other shops." if held_by_others else ""), "available_units": free}

    def t_set_order_items(self, items) -> dict:
        """Batch version used by the LLM: one tool round for a whole multi-item order."""
        if (e := self._need_identity()):
            return e
        last = self._retailer_said(1)
        if self.s.transcript and "[low speech-recognition confidence]" in last:
            return {"ok": False, "error": "Speech recognition was unsure what the retailer said. NOTHING was changed. "
                    "Ask them to repeat the product and quantity (or repeat back what you understood and ask "
                    "yes/no). Do not answer for them; wait for their reply."}
        complaint_pending = self.s.transcript and sounds_like_complaint(last) \
            and not any(e["type"] == "complaint" for e in self.s.events)
        if complaint_pending and not (mentions_quantity(last, self.s.language) and matching_skus(last, self.store.products)):
            return {"ok": False, "error": "The retailer is complaining about a PREVIOUS order, not ordering now. "
                    "NOTHING was changed. Apologise, call log_complaint with the details, give the ticket id, "
                    "then gently ask if they want to order anything today."}
        if isinstance(items, dict):
            items = [items]
        results = []
        for it in items or []:
            r = self.t_set_order_item(it.get("sku_id", ""), it.get("quantity_units"))
            r.pop("order", None)
            results.append({"sku_id": it.get("sku_id"), **r})
        out = {"results": results, "order": self._lines()}
        hints = [r.pop("next_step") for r in results if "next_step" in r]
        if hints:
            out["next_step"] = hints[-1]
        if any(not r.get("ok") for r in results):
            out["note"] = "Some items were NOT added (see results). Tell the retailer about those, and ask what they want."
        if complaint_pending:  # grumbled about a past delivery AND ordered in one breath: do both
            out["also"] = ("They also complained about a previous order: apologise in a few words, call log_complaint "
                           "with the details and give the ticket id, then continue the order.")
        return out

    def _lines(self) -> dict:
        lines, total = [], 0.0
        for sku, qty in self.s.order.items():
            p = self.store.products[sku]
            val = qty * p.price
            total += val
            lines.append({"sku_id": sku, "product": p.label, "quantity_units": qty, "selling_unit": p.selling_unit,
                          "unit_price_inr": p.price, "line_value_inr": round(val, 2)})
        return {"lines": lines, "order_value_inr": round(total, 2)}

    def t_get_order_summary(self) -> dict:
        if (e := self._need_identity()):
            return e
        if not self.s.order:
            return {"ok": False, "error": "Order is empty."}
        xs = self.s.cross_sell_offered
        if xs and xs not in self.s.order and not self.s.cross_sell_nudged:
            self.s.cross_sell_nudged = True
            p = self.store.products[xs]
            said = " ".join(t.get("text", "") for t in self.s.transcript if t["role"] == "agent").lower()
            if p.brand.lower() not in said and p.name.lower() not in said:
                xs_rec = cross_sell(self.store, self.s.retailer, exclude=set(self.s.order))
                return {"ok": False, "error": "NOT READY FOR READ-BACK. Do NOT read the order back in this turn.",
                        "do_this_now": f"Offer the one cross-sell in ONE short sentence and ask if they'd like to "
                                       f"try it: {p.label}. Reason you may give: {xs_rec.reason if xs_rec else ''}. "
                                       f"Do not propose a quantity.",
                        "after": "If they say yes, ask how many (unless they said a number), then set_order_items; "
                                 "if they decline, accept gracefully. Then call get_order_summary again and read back."}
        self.s.readback_version = self.s.order_version
        return {"ok": True, **self._lines(),
                "instruction": "Read back in ONE reply: '<name> ji, ek baar aapka order confirm kar leti hoon:' then "
                               "product (with pack size) + quantity for EVERY line, then the only question: 'kya main "
                               "order place kar doon?'. "
                               "No prices or total unless they ask. If they change anything, update and read back again."}

    def t_confirm_order(self, retailer_confirmation: str) -> dict:
        if (e := self._need_identity()):
            return e
        if self.s.confirmed_order_id:
            return {"ok": False, "error": f"Order already placed: {self.s.confirmed_order_id}"}
        if not self.s.order:
            return {"ok": False, "error": "Order is empty."}
        last = self._retailer_said(1)
        if self.s.transcript and not is_affirmative(last):
            self.s.confirm_refused = True  # the agent must now ask clearly, not sign off (checked in agent._turn)
            return {"ok": False, "error": f"The retailer's last words ('{last}') are not a clear yes to the summary. "
                    "Order NOT placed. Ask clearly: shall I place this order?"}
        if self.s.readback_version != self.s.order_version:
            return {"ok": False, "error": "The order changed after the last read-back (or was never read back). "
                    "Call get_order_summary, read it back in full and get confirmation again."}
        lines = self._lines()
        try:  # re-validate against live stock at the moment of confirmation, then allocate
            self.store.reserve(self.s.retailer.distributor_id, list(self.s.order.items()), self.s.call_id)
        except ValueError as e:  # e.g. this call's hold lapsed and another shop's order took the stock
            return {"ok": False, "error": f"Order NOT placed: {e}. Stock changed while we were talking. Apologise "
                    "briefly, call check_stock, offer what is available (never name other shops), then read back "
                    "the revised order and confirm again."}
        r = self.s.retailer
        order_id = "ORD-" + dt.datetime.now().strftime("%Y%m%d") + "-" + uuid.uuid4().hex[:6].upper()
        record = {
            "order_id": order_id, "created_at": dt.datetime.now().isoformat(timespec="seconds"),
            "retailer_id": r.retailer_id, "retailer_name": r.name, "distributor_id": r.distributor_id,
            "channel": f"ai_telecall_{self.s.channel}", "call_id": self.s.call_id, "language": self.s.language,
            "lines": lines["lines"], "order_value_inr": lines["order_value_inr"], "currency": "INR",
            "pricing_basis": "Distributor_Billing_Price_INR", "confirmation_status": "CONFIRMED",
            "retailer_confirmation": retailer_confirmation,
            "cross_sell_accepted": bool(self.s.cross_sell_offered and self.s.cross_sell_offered in self.s.order),
        }
        records.append("orders", record)
        self.s.confirmed_order_id = order_id
        return {"ok": True, "order_id": order_id, "order_value_inr": lines["order_value_inr"],
                "next_step": "Close warmly and briefly, like: 'Thank you, Sharma ji. Aapka order successfully capture ho gaya hai. "
                             "Dhanyavaad!' (in their language and script; if you don't know their name, just 'Thank "
                             "you ji'). The call then ends automatically."}

    # -- exceptions / CRM tasks ----------------------------------------------------------------
    def _call_back_time(self, call_at: str) -> dt.datetime:
        """The time they asked for; if none (or unusable), the start of their next calling window."""
        now = dt.datetime.now()
        try:
            t = dt.datetime.fromisoformat((call_at or "").strip().replace("T", " ")[:16])
            if t > now - dt.timedelta(minutes=5):
                return t
            if t > now - dt.timedelta(days=1):  # "9 baje" said at 11:00 means tomorrow 9:00, not the past
                return t + dt.timedelta(days=1)
        except ValueError:
            pass
        m = re.match(r"(\d{1,2}):(\d{2})", self.s.retailer.calling_window or "")
        if not m:
            return now + dt.timedelta(hours=2)
        t = now.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
        return t if t > now else t + dt.timedelta(days=1)

    def t_schedule_callback(self, when: str, reason: str, call_at: str = "", needs_human: bool = False) -> dict:
        due = self._call_back_time(call_at)
        rec = self.s.log("callback", when=when, reason=reason, needs_human=needs_human, status="open",
                         due_at=due.isoformat(timespec="minutes"))
        return {"ok": True, "task_id": rec["id"], "call_back_at": due.strftime("%A %d %b, %H:%M"),
                "instruction": "Tell them in one short line when you'll call back (day and time in their language, "
                               "e.g. 'ठीक है जी, मैं आज शाम 5 बजे call करती हूँ।'), thank them, then "
                               "end_call(outcome='callback_scheduled')."}

    def t_log_complaint(self, details: str, category: str = "other") -> dict:
        if (e := self._need_identity()):
            return e
        rec = self.s.log("complaint", category=category, details=details, status="open",
                         assigned_to="distributor_service_desk")
        return {"ok": True, "ticket_id": rec["id"],
                "instruction": "Apologise, give the ticket id, say the team will verify and resolve it. Do not promise "
                               "refunds/credits. Then ask (gently) if they still want to place today's order."}

    def t_escalate_to_human(self, reason: str, urgency: str = "normal") -> dict:
        rec = self.s.log("escalation", reason=reason, urgency=urgency, status="open", assigned_to="area_sales_rep")
        return {"ok": True, "ticket_id": rec["id"],
                "instruction": "Tell the retailer a sales representative will call them back (within the same "
                               "working day for high urgency). Do not obstruct the request."}

    def t_mark_do_not_call(self, reason: str) -> dict:
        self.store.set_do_not_call(self.s.retailer.retailer_id)  # saved in the database
        rec = self.s.log("do_not_call", reason=reason, status="applied")
        return {"ok": True, "task_id": rec["id"]}

    def t_log_market_insight(self, insight: str) -> dict:
        rec = self.s.log("market_insight", insight=insight)
        return {"ok": True, "id": rec["id"]}

    def t_switch_language(self, language: str) -> dict:
        self.s.language = languages.resolve(language)
        return {"ok": True, "language": self.s.language,
                "instruction": f"Reply from now on in {self.s.language} ({languages.script_hint(self.s.language)})."}

    def t_end_call(self, outcome: str, summary: str = "") -> dict:
        if self.s.ended:
            return {"ok": True, "note": "call already ended"}
        if outcome == "order_placed" and not self.s.confirmed_order_id:
            return {"ok": False, "error": "No order has been confirmed. Use another outcome or finish the order."}
        # Don't let the agent hang up on a draft order without asking once whether to place or drop it.
        # A retailer hang-up ("(hung up)") always ends the call.
        hung_up = bool(self.s.transcript) and self.s.transcript[-1].get("text") == "(hung up)"
        if outcome in ("no_order", "complaint_logged") and self.s.order and not self.s.confirmed_order_id \
                and not hung_up and not getattr(self.s, "asked_drop_order", False):
            self.s.asked_drop_order = True
            return {"ok": False, "error": "There is an unconfirmed order. Don't end yet: ask clearly whether to place "
                    "this order or cancel it. If they say cancel, end_call(no_order)."}
        self.s.ended, self.s.outcome = True, outcome
        db.release_holds(self.s.call_id)  # unconfirmed items go back to the shared stock
        if any(t["role"] == "retailer" and t["text"] != "(hung up)" for t in self.s.transcript):
            db.close_callbacks(self.s.retailer.retailer_id, self.s.call_id)  # we reached them: earlier call-backs done
        records.append("calls", {
            "call_id": self.s.call_id, "retailer_id": self.s.retailer.retailer_id, "channel": self.s.channel,
            "started_at": self.s.started_at, "ended_at": dt.datetime.now().isoformat(timespec="seconds"),
            "outcome": outcome, "summary": summary, "order_id": self.s.confirmed_order_id,
            "language_final": self.s.language, "events": [e["id"] for e in self.s.events],
            "turns": len(self.s.transcript), "transcript": self.s.transcript})
        return {"ok": True}
