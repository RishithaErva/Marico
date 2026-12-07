"""Call session state + the tools the LLM may call.

Every rule that must never be violated (stock limits, valid SKUs, integer quantities,
no order without read-back + explicit confirmation, no private data before identity
is verified, no calls to do-not-call retailers) is enforced HERE in code, not in the prompt.
"""
from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from . import languages, records
from .data import DataStore, Retailer
from .recommender import alternatives, cross_sell, replenishment
from .understanding import ambiguous_for, is_affirmative, mentions_quantity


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
    _fn("verify_identity",
        "Call once the person on the phone has confirmed (or denied) they are the named retailer / speak for the shop. "
        "Returns the retailer's purchase history, recommendations and stock ONLY if confirmed=true.",
        {"confirmed": {"type": "boolean"}, "note": {"type": "string", "description": "who answered, if not the retailer"}},
        ["confirmed"]),
    _fn("check_stock", "Check distributor stock, status and price for SKUs. Returns in-stock alternatives for unavailable SKUs.",
        {"sku_ids": {"type": "array", "items": {"type": "string"}}}, ["sku_ids"]),
    _fn("set_order_item",
        "Set the quantity (in selling units: pieces / packs / sachets) of one SKU in the draft order. This REPLACES any "
        "previous quantity for that SKU. Use quantity 0 to remove it. Only call once SKU and quantity are unambiguous.",
        {"sku_id": {"type": "string"}, "quantity_units": {"type": "integer"}}, ["sku_id", "quantity_units"]),
    _fn("get_order_summary",
        "Get the current draft order with line values and total, to read back to the retailer. Must be called (and the "
        "result read out in full) after the last change and before confirm_order."),
    _fn("confirm_order",
        "Finalise the order. Only after the retailer explicitly said yes to the full read-back summary.",
        {"retailer_confirmation": {"type": "string", "description": "the retailer's words of confirmation"}},
        ["retailer_confirmation"]),
    _fn("schedule_callback", "Record a callback request (busy now, call later, or wants a human to call back).",
        {"when": {"type": "string", "description": "requested time, as said by the retailer, e.g. 'today after 5 PM'"},
         "reason": {"type": "string"}, "needs_human": {"type": "boolean"}}, ["when", "reason"]),
    _fn("log_complaint", "Record a complaint (e.g. wrong quantity in previous order, damaged goods, billing issue).",
        {"details": {"type": "string"}, "category": {"type": "string", "enum": [
            "wrong_quantity", "wrong_product", "damaged", "delivery_delay", "billing", "other"]}},
        ["details", "category"]),
    _fn("escalate_to_human", "Hand over to a human sales representative / supervisor.",
        {"reason": {"type": "string"}, "urgency": {"type": "string", "enum": ["normal", "high"]}}, ["reason"]),
    _fn("mark_do_not_call", "Retailer asked not to be called again. Records the do-not-call preference.",
        {"reason": {"type": "string"}}, ["reason"]),
    _fn("log_market_insight", "Record useful market intelligence (competitor promotion, demand trend, new product ask).",
        {"insight": {"type": "string"}}, ["insight"]),
    _fn("switch_language", "Switch the spoken language when the retailer switches or asks for another language.",
        {"language": {"type": "string", "enum": list(languages.LANGUAGES)}}, ["language"]),
    _fn("end_call", "End the call after saying goodbye.",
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
        return {
            "retailer": {"id": r.retailer_id, "shop": r.name, "city": r.city, "outlet_type": r.outlet_type,
                         "segment": r.segment, "distributor_id": r.distributor_id,
                         "purchase_cycle_days": r.purchase_frequency_days,
                         "typical_order_value_inr": r.typical_order_value, "preferred_brands": r.preferred_brands},
            "recent_purchases": [{"sku_id": h.sku_id, "product": self.store.products[h.sku_id].label,
                                  "last_qty": h.last_qty, "previous_qty": h.prev_qty,
                                  "avg_monthly_qty": h.avg_monthly_qty, "last_order_date": h.order_date.isoformat(),
                                  "days_since": h.days_since} for h in hist],
            "replenishment_recommendations": [x.to_dict() for x in recs],
            "cross_sell_recommendation": xs.to_dict() if xs else None,
            "stock_note": "Recommended quantities are already capped at distributor stock.",
        }

    def t_verify_identity(self, confirmed: bool, note: str = "") -> dict:
        if not confirmed:
            self.s.identity_verified = False
            self.s.log("wrong_contact", note=note or "person answering is not the registered retailer")
            return {"ok": True, "instruction": "Do NOT disclose any order history, prices agreed or business details. "
                    "Politely ask if the owner is available or when to call back; otherwise apologise and end_call(outcome='wrong_person')."}
        self.s.identity_verified = True
        return {"ok": True, **self.retailer_context()}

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
            st = self.store.stock_for(self.s.retailer.distributor_id, p.sku_id)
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
            self.s.order_version += 1
            return {"ok": True, "removed": p.label if removed else None, "order": self._lines()}
        st = self.store.stock_for(self.s.retailer.distributor_id, p.sku_id)
        if st.available <= 0:
            return {"ok": False, "error": f"{p.label} is out of stock at the distributor; NOT added.",
                    "in_stock_alternatives": alternatives(self.store, self.s.retailer.distributor_id, p.sku_id)}
        if qty > st.available:
            return {"ok": False, "error": f"Only {st.available} units of {p.label} available; NOT added. "
                    f"Ask if they want {st.available} now (rest can follow later) or a different quantity.",
                    "available_units": st.available}
        if qty < p.moq:
            return {"ok": False, "error": f"Minimum order is {p.moq} units."}
        # Guardrails on what the retailer actually said (not what the model thinks they said).
        recent = self._retailer_said(2)
        if self.s.transcript and not mentions_quantity(recent) and not is_affirmative(self._retailer_said(1)) \
                and self.s.order.get(p.sku_id) != qty:
            return {"ok": False, "error": "The retailer has not stated a quantity (e.g. 'thoda zyada', 'a few more'). "
                    "NOT added. Ask them for the exact number of pieces/packs."}
        options = ambiguous_for(self._retailer_said(1), p.sku_id, self.store.products)
        if options:
            hist = {h.sku_id for h in self.store.history.get(self.s.retailer.retailer_id, [])}
            usual = [o for o in options if o in hist]
            return {"ok": False, "error": "The retailer's words match several products; NOT added. Ask which one "
                    "(brief list) before adding." + (f" They usually buy {self.store.products[usual[0]].label}: "
                    f"you may suggest it, but they must confirm." if len(usual) == 1 else ""),
                    "options": [self.store.products[o].label for o in options]}
        previous = self.s.order.get(p.sku_id)
        self.s.order[p.sku_id] = qty
        self.s.order_version += 1
        out = {"ok": True, "set": {"sku_id": p.sku_id, "product": p.label, "quantity_units": qty,
                                   "selling_unit": p.selling_unit, "previous_quantity": previous},
               "order": self._lines()}
        xs = self.s.cross_sell_offered
        if xs and xs not in self.s.order and not self.s.cross_sell_nudged:
            out["next_step"] = (f"When they finish their own items, offer the cross-sell "
                                f"{self.store.products[xs].label} once, before reading the order back.")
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
                        "do_this_now": f"Offer the one cross-sell in ONE short sentence and ask if they want it: "
                                       f"{p.label}, suggested {xs_rec.suggested_qty if xs_rec else 2} units. "
                                       f"Reason you may give: {xs_rec.reason if xs_rec else ''}",
                        "after": "If they accept, set_order_item; if they decline, accept gracefully. Then call "
                                 "get_order_summary again and read back."}
        self.s.readback_version = self.s.order_version
        return {"ok": True, **self._lines(),
                "instruction": "Read back EVERY line (product, pack size, quantity) and the total value, then ask "
                               "for explicit confirmation. If they change anything, update and read back again."}

    def t_confirm_order(self, retailer_confirmation: str) -> dict:
        if (e := self._need_identity()):
            return e
        if self.s.confirmed_order_id:
            return {"ok": False, "error": f"Order already placed: {self.s.confirmed_order_id}"}
        if not self.s.order:
            return {"ok": False, "error": "Order is empty."}
        last = self._retailer_said(1)
        if self.s.transcript and not is_affirmative(last):
            return {"ok": False, "error": f"The retailer's last words ('{last}') are not a clear yes to the summary. "
                    "Order NOT placed. Ask clearly: shall I place this order?"}
        if self.s.readback_version != self.s.order_version:
            return {"ok": False, "error": "The order changed after the last read-back (or was never read back). "
                    "Call get_order_summary, read it back in full and get confirmation again."}
        lines = self._lines()
        try:  # re-validate against live stock at the moment of confirmation, then allocate
            self.store.reserve(self.s.retailer.distributor_id, list(self.s.order.items()))
        except ValueError as e:
            return {"ok": False, "error": f"{e}. Stock changed; re-check stock and revise the order."}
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
        return {"ok": True, "order_id": order_id, "order_value_inr": lines["order_value_inr"]}

    # -- exceptions / CRM tasks ----------------------------------------------------------------
    def t_schedule_callback(self, when: str, reason: str, needs_human: bool = False) -> dict:
        rec = self.s.log("callback", when=when, reason=reason, needs_human=needs_human, status="open")
        return {"ok": True, "task_id": rec["id"]}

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
        self.s.retailer.do_not_call = True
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
        self.s.ended, self.s.outcome = True, outcome
        records.append("calls", {
            "call_id": self.s.call_id, "retailer_id": self.s.retailer.retailer_id, "channel": self.s.channel,
            "started_at": self.s.started_at, "ended_at": dt.datetime.now().isoformat(timespec="seconds"),
            "outcome": outcome, "summary": summary, "order_id": self.s.confirmed_order_id,
            "language_final": self.s.language, "events": [e["id"] for e in self.s.events],
            "turns": len(self.s.transcript), "transcript": self.s.transcript})
        return {"ok": True}
