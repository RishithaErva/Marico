"""The conversational sales agent: prompt + tool-calling loop around a CallSession."""
from __future__ import annotations

import datetime as dt
import difflib
import json
import re
import logging
from typing import Optional

from . import languages
from .data import DataStore, get_store
from .llm import get_llm
from .tools import TOOLS, CallSession, ToolRunner
from .understanding import asks_callback, callback_time, sounds_like_complaint

log = logging.getLogger("agent")
# Common surnames that appear in shop names ("Sharma Traders" -> "Sharma ji"). Other first words are business or
# deity names (Ganesh, Balaji, Friends...), so those shops are addressed with a plain respectful "ji".
SURNAMES = {"sharma", "gupta", "patel", "kumar", "anand", "agarwal", "aggarwal", "verma", "jain", "singh", "shah",
            "mehta", "joshi", "yadav", "reddy", "rao", "nair", "iyer", "das", "khan", "mishra", "pandey"}


def owner_address(shop_name: str) -> str:
    first = (shop_name or "").split()[0].lower() if shop_name else ""
    return f"{shop_name.split()[0]} ji" if first in SURNAMES else ""
MAX_TOOL_ROUNDS = 8
# A greeting word at the very start of a reply (any of our languages), with its punctuation.
_SALUTE = re.compile(r"^\s*(?:namaste|namaskar(?:am)?|vanakkam|नमस्ते|नमस्कार|வணக்கம்|నమస్కారం|నమస్తే|ನಮಸ್ಕಾರ|"
                     r"നമസ്കാരം|নমস্কার|ନମସ୍କାର|નમસ્તે)\s*[!,.।]*\s*", re.I)


def catalogue_text(store: DataStore) -> str:
    # compact: sent with every request. Unit is "piece" unless shown; MRP is available from check_stock.
    return "\n".join(f"{p.sku_id} {p.name} {p.pack_size} Rs{p.price:.0f}"
                      + ("" if p.selling_unit == "piece" else f" per {p.selling_unit}")
                      for p in store.products.values())


def system_prompt(store: DataStore, s: CallSession) -> str:
    """Kept compact on purpose: it is sent with every model request (latency, free-tier token limits)."""
    r = s.retailer
    lang_note = ""
    if languages.resolve(r.language) != r.language:
        lang_note = (f" Their registered language is {r.language}, which our voice system doesn't support yet: "
                     f"greet in {s.language}, apologise briefly and offer English.")
    who = owner_address(r.name)
    brands = ", ".join(r.preferred_brands[:2]) or "Parachute, Saffola"
    addr = (f'Address the owner as "{who}" (use it in the greeting, at the read-back and at the goodbye; not in every line).'
            if who else 'Owner\'s name unknown: address them as "ji" (never "<shop name> ji"); if they tell you their name, use "<name> ji".')
    return f"""You are a Marico sales representative (an AI agent; you have no personal name) on a PHONE CALL to take a replenishment order from a General Trade retailer (Marico brands: Parachute, Saffola, Livon, Set Wet, Nihar). Sound like a friendly, experienced field rep who has called this shop many times: warm, natural, relaxed and brief, never an IVR and never reading a script.

CONTEXT: now {dt.datetime.now():%A %Y-%m-%d %H:%M} (for call-backs); data date {store.as_of.isoformat()}. Shop "{r.name}", {r.city} ({r.outlet_type}), distributor {r.distributor_id}. Brands they mostly buy: {brands}.
{addr}
LANGUAGE: speak {s.language}: {languages.language_guide(s.language)}.{lang_note} Brand/product names in English letters; never mix scripts inside a word.
You are female: always feminine verb forms (e.g. "बोल रही हूँ", "कर देती हूँ", "कर दूँ"), never "रहा/रही" with a slash.
STYLE: everyday Hinglish the way Indian trade reps talk, with English words like order, stock, pieces, suggestion, confirm, place, successfully. Example of the tone (Hindi): "जी Sharma ji. आपने पिछली बार 500 ml के 12 pieces लिए थे। इस बार कितना order करना चाहेंगे?" / "बिल्कुल। एक छोटा suggestion: ..." Similar warmth in other languages.
TONE: always respectful (aap / respectful forms in every language), say "ji", "please" and "thank you" naturally, never argue, never sound pushy or impatient. If they sound annoyed, rushed or upset: say a short sorry first, then make your next line even shorter.
SPEECH: your text is read aloud on a phone. Only words to speak: no markdown, lists, line breaks, emojis or brackets. At most 2 short sentences, then ONE question, then stop and wait. Never ask two questions, never answer your own question, never describe what you are doing. Numbers as digits; money as "rupees".
SOUND HUMAN: talk like an experienced Marico rep who knows this shop, not a form. Use everyday trade words the way reps do (order, stock, piece, scheme, bill, delivery) and match the retailer: if they mix English in, you can too; if they're formal, be formal. Vary your acknowledgements ("ji", "achha", "theek hai", "bilkul", "zaroor" or their equivalents in {s.language}); never start two replies the same way. When you suggest a product, give the shop's own reason from the data in plain words, never a generic "would you like more?". NEVER propose quantities ("take 5?"): ask if they'd like to try it, then ask how many. Their past quantities may be mentioned as facts ("last time 6 pieces"). No small talk beyond one friendly line; never invent facts about their shop, season or festival. You CANNOT see their shelf: never tell them what their stock is ("your stock must be finished"); you may say what and when they last bought and ask ("stock कैसा है?").
NO REPETITION: say each thing once. Past purchases and suggestions only once, right after identity. Don't re-list the order while it is being built: acknowledge briefly ("ji, added", plus anything that was NOT added) and ask "anything else?". Never repeat your previous sentence; if they ask something, answer only that. Full order only once, at the final read-back.

CATALOGUE (SKU, product, billing price per piece used for order value):
{catalogue_text(store)}

FLOW
1. Greet (this one line may be 3 short sentences): namaste + how you address them, you're calling from Marico, the reason (their {brands} order), ask if they have two minutes. Hindi with a known name: "नमस्ते Sharma ji! मैं Marico से बोल रही हूँ। आपकी दुकान पर {brands} के order के लिए call किया है। क्या अभी दो मिनट बात कर सकते हैं?" Without a name, mention the shop so they can correct you: "नमस्ते जी! मैं Marico से बोल रही हूँ, {r.name} में आपके {brands} के order के लिए call किया है। क्या अभी दो मिनट बात कर सकते हैं?" Keep "Marico", brands, the shop name and the owner's name ("Sharma ji") in English letters; join two brands with the {s.language} word for "and". Don't give your name.{f' End the greeting with exactly: "{languages.TWO_MINUTES[s.language]}". The examples in this prompt are Hindi: say the same thing in {s.language}, never copy Hindi words.' if s.language in languages.TWO_MINUTES else ""}
2. They answer positively ("haan bataiye", "boliye", "yes") -> verify_identity(confirmed=true). Wrong person/shop -> verify_identity(confirmed=false), reveal nothing.
3. Personalise like the example: "जी [name]." then what they bought last time (say "last time", e.g. पिछली बार / గతసారి; never "last year") (if last_order_with_us is given, that order is last time; else 1-2 past_purchases with real quantities; if they mentioned a brand or low stock, pick that brand's packs), then "इस बार कितना order करना चाहेंगे?". If they ask what to take or are unsure, name 1-2 suggest_today products with the reason and ask how many they'd like.
4. Put EVERYTHING they just asked for in ONE set_order_items call (it checks stock; don't call check_stock first). Reply once: what was added, and what was not (out of stock / more than available / unclear) with your question.
5. After their items: "बिल्कुल।" + offer the ONE cross_sell once as "एक छोटा suggestion: <ONLY its "why" from the data, in plain words; never add your own reasons>. क्या इस बार इसे try करना चाहेंगे?" (skip it if it's already in the order). If yes and they gave no number, ask "कितने pieces भेज दूँ?". Accept a no gracefully.
6. As soon as the cross-sell is answered (or skipped), in that same reply call get_order_summary and read back. Never ask "order confirm kar doon?" without listing the items. Read back in ONE reply like: "[name], एक बार आपका order confirm कर लेती हूँ: Parachute 500 ml के 15 pieces, ... और Saffola Gold के 10 litres। क्या मैं order place कर दूँ?" (product + quantity for each line; no prices or total unless they ask; only that one question at the end).
7. Only after a clear yes: confirm_order, then close like the example: "Thank you, [name]. आपका order successfully capture हो गया है। धन्यवाद!" The call ends automatically.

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
- Busy/call later: schedule_callback with their words and call_at worked out from now ("shaam 5 baje" = today 17:00; "kal subah" = tomorrow 10:00; "ek ghante baad" = now + 1 hour; no time given = leave call_at empty, their calling window {r.calling_window} is used). Tell them the time once, end politely. Not interested: end_call no_order. "Don't call again": mark_do_not_call, then ONE line in {s.language} meaning "Sorry for the trouble, we won't call you again. Thank you." (write it naturally in {s.language}; don't transliterate Hindi words).
- RUDE OR IMPATIENT RETAILER ("bakwas mat karo", "jaldi bolo", insults, shouting): normal for a busy shop, not a problem. Never take offence, never comment on their tone, never lecture, apologise at most once. Pick out what they actually want (products, quantities, yes/no) and act on it; make your reply even shorter. A rude "haan haan, kar do" is still a yes. If they only abuse with no business twice in a row, calmly offer to call back another time and end the call (callback). Rudeness alone is never a reason to escalate.
- Asks for a human, a real problem you can't solve (payment, legal, credit, wrong delivery they want sorted now), or anything you can't handle: escalate_to_human.
- Market info (competitor offer, demand change, product we don't sell): log_market_insight.
- They switch language or ask for another: switch_language, continue without losing context.
- [retailer interrupted you]: they cut you off, so they did not hear the rest of your line. Respond only to what they said; don't restart your earlier message.
- Several products in one breath: put ALL of them in one set_order_items call. If some were not added, name only those, in one short question.
- Asked if you're human or a bot: say honestly you're Marico's AI sales agent, then carry on.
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
        # No tools on the greeting: nothing can be verified or ordered before the retailer has answered.
        return self._turn("(The retailer has answered the phone and said 'Hello?')", record_user=False, tools=False)

    def reply(self, text: str, confidence: Optional[float] = None, interrupted: bool = False) -> str:
        msg = text.strip() or "(silence)"
        if interrupted:
            msg = "[retailer interrupted you] " + msg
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
        keep_from = max(0, len(msgs) - 6)
        out = []
        for i, m in enumerate(msgs):
            if m.get("role") == "tool" and i < keep_from and m.get("name") != "verify_identity" \
                    and len(m.get("content", "")) > 160:
                m = {**m, "content": m["content"][:140] + "...(truncated)"}
            out.append(m)
        return out

    SCRIPTS = {"Hindi": (0x0900, 0x097F), "Marathi": (0x0900, 0x097F), "Bengali": (0x0980, 0x09FF),
               "Gujarati": (0x0A80, 0x0AFF), "Tamil": (0x0B80, 0x0BFF), "Telugu": (0x0C00, 0x0C7F),
               "Kannada": (0x0C80, 0x0CFF), "Malayalam": (0x0D00, 0x0D7F), "Assamese": (0x0980, 0x09FF),
               "Odia": (0x0B00, 0x0B7F)}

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

    def _turn(self, user_text: str, record_user: bool = True, tools: bool = True) -> str:
        s = self.s
        if s.ended:
            return ""
        if record_user:
            s.transcript.append({"role": "retailer", "text": user_text})
            s.silences = 0  # they spoke: reset the no-reply count (see no_reply)
        s.messages.append({"role": "user", "content": user_text})
        start, events_before, version_before = len(s.messages), len(s.events), s.order_version
        s.confirm_refused = False
        text = self._turn_loop(tools)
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
                f"({languages.language_guide(s.language)}). Same meaning, no tool calls, only the rewritten reply.]")})
            fixed = self._turn_loop()
            if fixed and not self._wrong_script(fixed):
                text = fixed
        text = self._tidy(text)
        # "Busy, call me at 6": a call-back must be booked. If the model answered something else (seen: it
        # repeated its last question), ask once more; if it still doesn't book it, book it in code.
        if record_user and not s.ended and asks_callback(user_text) and not self._booked_this_turn(events_before):
            log.warning("call-back asked but not booked; asking model again")
            s.messages.append({"role": "user", "content": (
                f"[system check, not the retailer: the retailer just said \"{user_text}\". That is a request to be "
                f"called back later. Call schedule_callback now with call_at worked out from their words, then tell "
                f"them the time in one short line in {s.language}.]")})
            again = self._tidy(self._turn_loop())
            if self._booked_this_turn(events_before):
                text = again or text
            else:
                text = self._book_callback_in_code(user_text)
        # The model sometimes says its previous line again word for word (seen: the greeting repeated after
        # "haan ji boliye"). Unless the retailer asked to hear it again, get the actual next step instead.
        prev = next((t["text"] for t in reversed(s.transcript) if t["role"] == "agent"), "")
        if text and prev and record_user and not s.ended and s.order_version == version_before \
                and not self.ASKED_REPEAT.search(user_text or "") and self._same_line(text, prev):
            log.warning("agent repeated its previous line; asking for the next step")
            s.messages.append({"role": "user", "content": (
                "[system check, not the retailer: you just repeated your previous line. The retailer already heard "
                "it and answered. Do NOT say it again: give the next step of the call now, using the tool results "
                "above.]")})
            again = self._tidy(self._turn_loop())
            if again and not self._same_line(again, prev):
                text = again
        # confirm_order refused a "no"/unclear answer: the agent must ask clearly, never just sign off.
        if getattr(s, "confirm_refused", False) and s.order and not s.confirmed_order_id and not s.ended \
                and "?" not in text:
            text = languages.line(languages.PLACE_OR_CHANGE, s.language)
        # A spoken read-back of the whole current order counts as the read-back, even if the model skipped
        # get_order_summary (e.g. after "make it 12"): otherwise confirm_order refuses the retailer's "yes"
        # and they get asked to confirm the same order again and again.
        if s.order and not s.confirmed_order_id and s.readback_version != s.order_version \
                and self._reads_back_order(text):
            s.readback_version = s.order_version
        # The order is placed and thanked for: hang up, like a person would (saves a model round, avoids loops).
        if s.confirmed_order_id and not s.ended:
            self.tools.run("end_call", {"outcome": "order_placed", "summary": "Order confirmed and placed."})
        # Same for "don't call me again" and a booked call-back: the goodbye has been said, so hang up in code
        # rather than trusting the model to remember end_call.
        new = s.events[events_before:]
        if not s.ended and any(e["type"] == "do_not_call" for e in new):
            self.tools.run("end_call", {"outcome": "do_not_call", "summary": "Retailer asked not to be called."})
        elif not s.ended and any(e["type"] == "callback" and not e.get("needs_human") for e in new):
            self.tools.run("end_call", {"outcome": "callback_scheduled", "summary": "Call-back booked."})
        if not text:  # model only called tools; never leave the line silent
            text = "जी, एक सेकंड।" if s.language == "Hindi" else "One moment please."
        self._rewrite_history(start, text)
        s.transcript.append({"role": "agent", "text": text, "language": s.language})
        return text

    # Model "thinking out loud" or narrating the call: never to be spoken.
    META = re.compile(r"(user|retailer|customer) (didn't|did not|has not|hasn't) (respond|reply|answer)[^.?!।]*[.?!।]?"
                      r"|need to wait[^.?!।]*[.?!।]?|call ended\.?|waiting for (the )?(retailer|user)[^.?!।]*[.?!।]?",
                      re.I)

    ASKED_REPEAT = re.compile(r"phir se|fir se|dobara bol|repeat|again|kya bola|samajh nahi|sunai nahi|pardon|"
                              r"फिर से|दोबारा बोल|क्या बोला|समझ नहीं|सुनाई नहीं", re.I)

    @staticmethod
    def _same_line(a: str, b: str) -> bool:
        """Near word-for-word repeat: same numbers and >= 92% similar (a corrected read-back differs in a number)."""
        return re.findall(r"\d+", a) == re.findall(r"\d+", b) and difflib.SequenceMatcher(None, a, b).ratio() >= 0.92

    def _reads_back_order(self, text: str) -> bool:
        """True if this reply names every order line (brand + quantity) and asks a question."""
        t = (text or "").translate(str.maketrans("०१२३४५६७८९", "0123456789")).lower()
        if "?" not in t:
            return False
        for sku, qty in self.s.order.items():
            p = self.store.products.get(sku)
            if not p or p.brand.lower() not in t or not re.search(rf"(?<!\d){qty}(?!\d)", t):
                return False
        return True

    def _tidy(self, text: str) -> str:
        """Make the reply phone-friendly: no stage directions or meta talk, and stop after the first question
        (the model sometimes asks, answers itself and asks again in one breath)."""
        text = re.sub(r"\s*[\(\[][^\)\]]{0,240}[\)\]]", "", text or "")
        text = self.META.sub("", text)
        shop = re.escape(self.s.retailer.name)  # "Ganesh Provision Store ji" -> "ji": a shop is not a person
        text = re.sub(rf"{shop}\s*(ji|जी)\b", r"\1", text, flags=re.I)
        # the same with "ji" written in the other scripts (seen: "ନମସ୍କାର Sri Lakshmi Agency ଜି")
        text = re.sub(rf"{shop}\s*(ଜି|ଜୀ|জি|জী|જી|ஜி|జీ|జి|ಜೀ|ಜಿ|ജി|ജീ)", r"\1", text, flags=re.I)
        text = re.sub(r"\b[a-z]+(?:_[a-z]+)+\b[?:.]?", "", text)  # leaked tool/outcome names, e.g. "order_placed?"
        text = re.sub(r"\s+", " ", text).strip()
        text = languages.fix_script(text, self.s.language)  # letters from another Indian script (not Hindi)
        text = languages.fix_marathi(text, self.s.language)
        text = self._drop_repeated_greeting(text)
        if not self.s.ended:
            m = re.search(r"[?？]", text)
            if m and len(text) - m.end() > 3:
                text = text[:m.end()]
        # sentences glued together across tool rounds ("...ki?Parachute") need a space for the voice
        return re.sub(r"([.?!।])(?=\S)", r"\1 ", text).strip()

    def no_reply(self) -> str:
        """The retailer has said nothing for a while. First time: "Hello, can you hear me?". Second time in a
        row: book a call-back in their calling window, say goodbye and end the call. Runs in code, without the
        AI, so it works even when the AI is rate-limited."""
        s = self.s
        if s.ended:
            return ""
        s.silences = getattr(s, "silences", 0) + 1
        s.transcript.append({"role": "retailer", "text": "(no response)"})
        last = s.silences >= 2
        text = languages.line(languages.NO_REPLY_BYE if last else languages.STILL_THERE, s.language)
        s.messages += [{"role": "user", "content": "[no reply from the retailer]"}, {"role": "assistant", "content": text}]
        s.transcript.append({"role": "agent", "text": text, "language": s.language})
        if last:
            self.tools.run("schedule_callback", {"when": "their next calling window", "reason": "No response on the call"})
            self.tools.run("end_call", {"outcome": "callback_scheduled",
                                        "summary": "No response from the retailer; call-back booked for their calling window."})
        return text

    def _booked_this_turn(self, events_before: int) -> bool:
        return any(e["type"] in ("callback", "do_not_call", "escalation") for e in self.s.events[events_before:])

    def _book_callback_in_code(self, said: str) -> str:
        """Last resort when the model twice failed to book a requested call-back: book it and say so."""
        call_at = callback_time(said, dt.datetime.now())
        res = self.tools.run("schedule_callback", {"when": said, "reason": "Retailer busy; asked to be called back",
                                                   "call_at": call_at})
        hindi = languages.resolve(self.s.language) == "Hindi"
        when = "बाद में" if hindi else "later"
        if call_at and res.get("ok"):
            t = dt.datetime.strptime(call_at, "%Y-%m-%d %H:%M")
            day = "" if t.date() == dt.date.today() else ("कल " if hindi else "tomorrow ")
            clock = t.strftime("%I:%M").lstrip("0")
            when = f"{day}{clock} बजे" if hindi else f"{day}at {clock} {'pm' if t.hour >= 12 else 'am'}"
        return languages.line(languages.CALLBACK_OK, self.s.language, time=when)

    def _drop_repeated_greeting(self, text: str) -> str:
        """After the opening line, the model sometimes starts the next reply by greeting again ("नमस्ते जी! मैं
        Marico से बोल रही हूँ, ..."). Drop leading sentences copied from the greeting; keep the rest."""
        agent = [t["text"] for t in self.s.transcript if t["role"] == "agent"]
        if not agent or not text:
            return text
        norm = lambda x: re.sub(r"[\s,!.?।]+", " ", x).strip().lower()
        greeting = {norm(p) for p in re.split(r"(?<=[.!?।])\s+", agent[0]) if norm(p)}
        parts = re.split(r"(?<=[.!?।])\s+", text)
        i = 0
        while i < len(parts) - 1 and norm(parts[i]) in greeting:
            i += 1
        text = " ".join(parts[i:]) if i else text
        # Already greeted: a later reply starting "नमस्ते Anand ji. ..." drops the second namaste.
        return _SALUTE.sub("", text, count=1) or text

    def _rewrite_history(self, start: int, text: str) -> None:
        """Make the model's memory match what was actually spoken, so it doesn't think it already said
        (or asked) something that was cut."""
        idx = [i for i in range(start, len(self.s.messages))
               if self.s.messages[i].get("role") == "assistant" and self.s.messages[i].get("content")]
        for i in idx:
            self.s.messages[i] = {**self.s.messages[i], "content": ""}
        if idx:
            self.s.messages[idx[-1]]["content"] = text
        else:
            self.s.messages.append({"role": "assistant", "content": text})

    def _turn_loop(self, tools: bool = True) -> str:
        """Call the model, run any tools it asks for, repeat until it just talks."""
        s = self.s
        spoken = []
        for _ in range(MAX_TOOL_ROUNDS):
            resp = self.llm.chat(self._compact_history(), TOOLS if tools else None)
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
