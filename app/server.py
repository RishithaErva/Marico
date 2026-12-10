"""FastAPI app: browser call simulator + Twilio voice webhooks + data/records APIs.

Run:  .venv/bin/uvicorn app.server:app --reload --port 8000
"""
from __future__ import annotations

import datetime as dt
import logging
import os
import pickle
import socket
from contextlib import contextmanager
from typing import Dict, Optional, Tuple
from xml.sax.saxutils import escape

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel

from . import db, languages, records
from .agent import Agent
from .data import ROOT, get_store
from .llm import load_dotenv  # noqa: F401  (ensures .env is loaded)
from .recommender import call_priority, daily_call_plan
from .tools import CallSession

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
app = FastAPI(title="Marico AI Telecaller")
store = get_store()
# Any number of server processes can run side by side on the same database (e.g. ports 8000 and 8001, or
# uvicorn --workers 4). Live call state is kept in the database (call_sessions), so a call can continue on
# whichever server the next request reaches; a short lease makes sure only one request works on a call at once.
SERVER = os.getenv("SERVER_NAME") or f"{socket.gethostname().split('.')[0]}-{os.getpid()}"
_cache: Dict[str, Tuple[int, Agent]] = {}  # call_id -> (version, agent): skip unpickling when nothing changed


def session_state(a: Agent) -> dict:
    s = a.s
    return {
        "call_id": s.call_id, "retailer_id": s.retailer.retailer_id, "language": s.language,
        "locale": languages.locale(s.language), "identity_verified": s.identity_verified,
        "order": a.tools._lines(), "order_id": s.confirmed_order_id, "ended": s.ended, "outcome": s.outcome,
        "events": s.events, "transcript": s.transcript, "started_at": s.started_at, "progress": _progress(a),
        "model": a.llm.model if a.llm.last else None, "served_by": SERVER,
    }


def _progress(a: Agent) -> dict:
    """Where the call is in the sales flow (drives the progress tracker in the UI)."""
    s = a.s
    said = " ".join(t.get("text", "") for t in s.transcript if t["role"] == "agent").lower()
    xs = store.products.get(s.cross_sell_offered or "")
    pitched = bool(xs and (xs.sku_id in s.order or xs.name.lower() in said or xs.brand.lower() in said))
    return {
        "greeted": bool(said), "identity": s.identity_verified, "ordering": bool(s.order) or bool(s.confirmed_order_id),
        "cross_sell": pitched, "cross_sell_product": xs.label if xs else None,
        "cross_sell_accepted": bool(xs and xs.sku_id in s.order),
        "readback": bool(s.confirmed_order_id) or (bool(s.order) and s.readback_version == s.order_version),
        "confirmed": bool(s.confirmed_order_id),
        "typical_order_value": s.retailer.typical_order_value,
    }


def new_session(retailer_id: str, channel: str, override_dnc: bool = False) -> Agent:
    r = store.retailer(retailer_id)
    if not r:
        raise HTTPException(404, f"Unknown retailer {retailer_id}")
    store.refresh_do_not_call()  # another server may have just recorded a do-not-call request
    if r.do_not_call and not override_dnc:
        raise HTTPException(409, f"{r.retailer_id} ({r.name}) is flagged Do-Not-Call. The agent will not dial.")
    try:
        # Phone calls use Twilio's voices, which can't read Odia script: those calls are made in Hindi.
        phone_odia = channel == "phone" and languages.resolve(r.language) == "Odia"
        agent = Agent(CallSession(retailer=r, channel=channel, language="Hindi" if phone_odia else ""))
    except RuntimeError as e:  # e.g. missing API key
        raise HTTPException(500, str(e))
    try:  # refuses if this shop is already on a live call (two operators / two servers dialling it)
        db.session_create(agent.s.call_id, r.retailer_id, pickle.dumps(agent.s), SERVER)
    except db.Busy as e:
        raise HTTPException(409, f"{e} Not dialling twice.")
    _cache[agent.s.call_id] = (1, agent)
    return agent


def _agent_for(call_id: str, version: int, state: bytes) -> Agent:
    cached = _cache.get(call_id)
    if cached and cached[0] == version:
        return cached[1]
    return Agent(pickle.loads(state))  # last turn ran on another server (or this one restarted)


@contextmanager
def call_turn(call_id: str):
    """Work on a call: take its lease, load the latest state, then save it back (whatever happens)."""
    try:
        version, state = db.session_claim(call_id, SERVER)
    except KeyError:
        raise HTTPException(404, "Unknown or expired call")
    except db.Busy as e:
        raise HTTPException(409, str(e))
    a = _agent_for(call_id, version, state)
    try:
        yield a
    finally:
        _cache[call_id] = (db.session_save(call_id, pickle.dumps(a.s), not a.s.ended, SERVER), a)


def get_agent(call_id: str) -> Agent:
    """Read-only view of a call (no lease)."""
    row = db.session_peek(call_id)
    if not row:
        raise HTTPException(404, "Unknown or expired call")
    return _agent_for(call_id, *row)


# ---------------------------------------------------------------- web simulator + data APIs
@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/retailers")
def retailers():
    out = []
    store.refresh_do_not_call()
    with store.planning_snapshot():
        prios = {r.retailer_id: call_priority(store, r) for r in store.retailers.values()}
    today = {}  # what happened on today's calls (latest call per shop): the plan updates as you work through it
    for c in db.query("SELECT c.retailer_id, c.outcome, c.order_id, o.order_value_inr FROM calls c "
                      "LEFT JOIN orders o USING (order_id) WHERE c.started_at >= ? AND c.ended_at IS NOT NULL "
                      "ORDER BY c.started_at", (dt.date.today().isoformat(),)):
        today[c["retailer_id"]] = {"outcome": c["outcome"], "order_id": c["order_id"],
                                   "order_value": c["order_value_inr"]}
    callbacks = {}
    for cb in db.open_callbacks():  # soonest first: keep each shop's earliest
        callbacks.setdefault(cb["retailer_id"], cb["due_at"])
    for r in store.retailers.values():
        p = prios[r.retailer_id]
        out.append({"retailer_id": r.retailer_id, "name": r.name, "city": r.city, "language": r.language,
                    "speech_language": languages.resolve(r.language), "segment": r.segment,
                    "outlet_type": r.outlet_type, "distributor_id": r.distributor_id,
                    "calling_window": r.calling_window, "do_not_call": r.do_not_call,
                    "decision": p["decision"], "reason": p["reason"], "priority_score": p["priority_score"],
                    "due_ratio": p["due_ratio"], "expected_order_value": p["expected_order_value"],
                    "callback_at": callbacks.get(r.retailer_id), "today": today.get(r.retailer_id)})
    return out


@app.get("/api/reminders")
def reminders():
    """Call-backs the retailers asked for: due now (overdue included) and coming up. Shared by all servers."""
    now = dt.datetime.now().isoformat(timespec="minutes")
    store.refresh_do_not_call()
    cbs = [cb for cb in db.open_callbacks()  # a shop that later said "don't call again" is not called back
           if not getattr(store.retailer(cb["retailer_id"]), "do_not_call", False)]
    return {"now": now, "due": [c for c in cbs if c["due_at"] and c["due_at"] <= now],
            "upcoming": [c for c in cbs if not c["due_at"] or c["due_at"] > now]}


@app.get("/api/retailers/{retailer_id}/preview")
def retailer_preview(retailer_id: str):
    """Console-only (operator view): what the agent will suggest on this call."""
    from .recommender import cross_sell, replenishment
    r = store.retailer(retailer_id)
    if not r:
        raise HTTPException(404)
    recs = replenishment(store, r)
    xs = cross_sell(store, r, exclude={x.sku_id for x in recs})
    hist = sorted(store.history.get(r.retailer_id, []), key=lambda h: h.days_since)
    # The latest order placed on our own calls comes first, then the historical purchases.
    placed = [{"product": x["product"], "qty": x["quantity_units"],
               "days": (dt.date.today() - dt.date.fromisoformat(x["created_at"][:10])).days}
              for x in db.query("SELECT l.product, l.quantity_units, o.created_at FROM order_lines l JOIN orders o "
                                "USING (order_id) WHERE o.order_id = (SELECT order_id FROM orders WHERE retailer_id = ? "
                                "ORDER BY created_at DESC LIMIT 1) ORDER BY l.sku_id", (r.retailer_id,))]
    return {"suggest": [{"product": x.label, "qty": x.suggested_qty, "stock": x.available_stock,
                         "status": x.stock_status} for x in recs],
            "cross_sell": {"product": xs.label, "qty": xs.suggested_qty, "why": xs.reason} if xs else None,
            "last": (placed + [{"product": store.products[h.sku_id].label, "qty": h.last_qty, "days": h.days_since}
                               for h in hist])[:3],
            "cycle_days": r.purchase_frequency_days, "typical_order_value": r.typical_order_value}


@app.get("/api/plan")
def plan():
    store.refresh_do_not_call()
    with store.planning_snapshot():
        return {"as_of": store.as_of.isoformat(), "plan": daily_call_plan(store)}


@app.get("/api/records/{kind}")
def get_records(kind: str):
    if kind not in ("orders", "tasks", "calls"):
        raise HTTPException(404)
    return records.read(kind)


@app.get("/api/export/orders.csv")
def export_orders():
    return Response(records.orders_csv(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="orders.csv"'})


@app.get("/api/insights")
def insights():
    """Dashboard numbers, straight from SQL."""
    q = lambda sql, *args: [dict(r) for r in db.query(sql, args)]  # noqa: E731
    store.refresh_do_not_call()
    with store.planning_snapshot():
        plan = daily_call_plan(store)
    to_call = [p for p in plan if p["decision"] == "call"]
    by_lang: Dict[str, int] = {}
    for p in to_call:
        by_lang[p["language"]] = by_lang.get(p["language"], 0) + 1
    totals = q("""SELECT (SELECT COUNT(*) FROM calls) AS calls, (SELECT COUNT(*) FROM orders) AS orders,
                         (SELECT COALESCE(SUM(order_value_inr),0) FROM orders) AS revenue,
                         (SELECT COALESCE(AVG(order_value_inr),0) FROM orders) AS avg_order,
                         (SELECT COALESCE(SUM(cross_sell_accepted),0) FROM orders) AS cross_sell_orders,
                         (SELECT COUNT(*) FROM tasks WHERE status='open') AS open_tasks""")[0]
    return {
        "totals": totals,
        "pipeline": {"retailers_to_call": len(to_call), "do_not_call": sum(p["decision"] == "skip" for p in plan),
                     "expected_value": round(sum(p["expected_order_value"] for p in to_call)),
                     "by_language": sorted(by_lang.items(), key=lambda x: -x[1])},
        "outcomes": q("SELECT COALESCE(outcome,'unknown') AS label, COUNT(*) AS n FROM calls GROUP BY 1 ORDER BY 2 DESC"),
        "revenue_by_brand": q("""SELECT p.brand AS label, ROUND(SUM(l.line_value_inr)) AS n FROM order_lines l
                                 JOIN products p USING (sku_id) GROUP BY 1 ORDER BY 2 DESC"""),
        "top_skus": q("""SELECT l.product AS label, SUM(l.quantity_units) AS n FROM order_lines l
                         GROUP BY 1 ORDER BY 2 DESC LIMIT 6"""),
        "orders_by_language": q("SELECT language AS label, COUNT(*) AS n FROM orders GROUP BY 1 ORDER BY 2 DESC"),
        "tasks_by_type": q("SELECT type AS label, COUNT(*) AS n FROM tasks GROUP BY 1 ORDER BY 2 DESC"),
        "stock_health": q("""SELECT CASE WHEN available_units <= 0 THEN 'Out of stock'
                                        WHEN stock_status LIKE 'Low%' THEN 'Low stock' ELSE 'Available' END AS label,
                                   COUNT(*) AS n FROM distributor_stock GROUP BY 1 ORDER BY 2 DESC"""),
    }


@app.get("/api/db")
def db_info():
    """Where the data lives, and how many rows each table has (shown on the Orders & tasks page)."""
    tables = ["retailers", "products", "purchase_history", "distributor_stock", "orders", "order_lines", "tasks",
              "calls"]
    return {"engine": "SQLite", "path": str(db.path().relative_to(ROOT)) if db.path().is_relative_to(ROOT)
            else str(db.path()), "tables": {t: db.query(f"SELECT COUNT(*) FROM {t}")[0][0] for t in tables}}


class StartReq(BaseModel):
    retailer_id: str
    override_dnc: bool = False


class SayReq(BaseModel):
    text: str
    confidence: Optional[float] = None
    interrupted: bool = False  # the retailer spoke over the agent (barge-in)


def _ai_down_message() -> str:
    missing = [k for k in ("GROQ_API_KEY", "GEMINI_API_KEY") if not os.getenv(k)]
    tip = (f"Add {missing[0]} to .env as a backup and restart, or wait a minute and press Enter to resend."
           if missing else "Both providers hit their free-tier limit at once: wait about a minute, then press "
                           "Enter to resend (your line is kept).")
    return f"The AI service is busy right now (free-tier rate limit). {tip}"


def _ai_error(e: Exception) -> HTTPException:
    logging.getLogger("server").error("LLM failure: %s", str(e)[:300])
    quota = "quota" in str(e).lower() or "429" in str(e)
    return HTTPException(503, _ai_down_message() if quota else f"AI service error: {str(e)[:200]}")


@app.post("/api/calls")
def start_call(req: StartReq):
    a = new_session(req.retailer_id, "web", req.override_dnc)
    with call_turn(a.s.call_id) as a:
        try:
            text = a.start()
        except Exception as e:  # noqa: BLE001  (provider errors must not crash the call UI)
            a.s.ended, a.s.outcome = True, "not_started"  # frees the shop for a new attempt
            raise _ai_error(e)
    return {"reply": text, **session_state(a)}


@app.post("/api/calls/{call_id}/say")
def say(call_id: str, req: SayReq):
    with call_turn(call_id) as a:
        n_msgs, n_tr = len(a.s.messages), len(a.s.transcript)
        try:
            text = a.reply(req.text, req.confidence, req.interrupted)
        except Exception as e:  # noqa: BLE001
            # roll back this turn so the retailer can simply repeat it once the AI is back
            del a.s.messages[n_msgs:]
            del a.s.transcript[n_tr:]
            raise _ai_error(e)
    return {"reply": text, **session_state(a)}


@app.post("/api/calls/{call_id}/silence")
def no_reply(call_id: str):
    """The browser saw no reply for a while: ask "can you hear me?", and on the second time end the call."""
    with call_turn(call_id) as a:
        text = a.no_reply()
    return {"reply": text, **session_state(a)}


@app.post("/api/calls/{call_id}/end")
def end_call(call_id: str):
    """Hang up. Works without the AI, so a call can always be closed."""
    with call_turn(call_id) as a:
        if not a.s.ended:
            a.s.transcript.append({"role": "retailer", "text": "(hung up)"})
            outcome = "order_placed" if a.s.confirmed_order_id else "no_order"
            note = "" if a.s.confirmed_order_id or not a.s.order else " Draft order was NOT confirmed, so no order was created."
            a.tools.run("end_call", {"outcome": outcome, "summary": "Call ended by hang-up." + note})
    return {"reply": "", **session_state(a)}


@app.get("/api/calls/{call_id}")
def call_state(call_id: str):
    return session_state(get_agent(call_id))


# ---------------------------------------------------------------- speech (server-side TTS)
_tts_cache: Dict[tuple, bytes] = {}


async def _azure_tts(text: str, voice: str) -> bytes:
    import httpx
    lang = "-".join(voice.split("-")[:2])
    ssml = (f"<speak version='1.0' xml:lang='{lang}'><voice name='{voice}'><prosody rate='-4%'>{escape(text)}"
            f"</prosody></voice></speak>")
    region = os.getenv("AZURE_SPEECH_REGION")
    async with httpx.AsyncClient(timeout=15) as client:
        r = await client.post(f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1", content=ssml.encode(),
                              headers={"Ocp-Apim-Subscription-Key": os.getenv("AZURE_SPEECH_KEY", ""),
                                       "Content-Type": "application/ssml+xml", "User-Agent": "ai-telecaller",
                                       "X-Microsoft-OutputFormat": "audio-24khz-48kbitrate-mono-mp3"})
    if r.status_code != 200:
        logging.getLogger("tts").warning("Azure TTS %s: %s", r.status_code, r.text[:200])
        raise HTTPException(502, "Azure speech failed")
    return r.content


@app.get("/api/tts")
async def tts(text: str, language: str = "Hindi"):
    """Neural TTS for the browser simulator, streamed so playback starts as soon as the first
    audio arrives. Indian-language speech then doesn't depend on the viewer's browser voices;
    the page falls back to browser speech on error."""
    import edge_tts

    text = languages.for_speech(text.strip()[:1500], language)
    if not text:
        raise HTTPException(400, "empty text")
    key = (text, languages.resolve(language))
    if key in _tts_cache:
        return Response(_tts_cache[key], media_type="audio/mpeg")
    voice = languages.azure_voice(language)
    if voice:  # Assamese / Odia with an Azure Speech key: Microsoft's native voice
        audio = await _azure_tts(text, voice)
        _tts_cache[key] = audio
        return Response(audio, media_type="audio/mpeg")

    async def gen():
        audio = bytearray()
        async for chunk in edge_tts.Communicate(text, languages.edge_voice(language), rate="-4%", pitch="+2Hz").stream():
            if chunk["type"] == "audio":
                audio.extend(chunk["data"])
                yield chunk["data"]
        if len(_tts_cache) > 300:
            _tts_cache.clear()
        _tts_cache[key] = bytes(audio)

    return StreamingResponse(gen(), media_type="audio/mpeg")


@app.get("/api/filler")
def filler(language: str = "Hindi"):
    return {"text": languages.filler(language)}


@app.get("/api/voice-kit")
def voice_kit(language: str = "Hindi"):
    """Context fillers ("noting that down...", "making the bill...") and listening sounds ("haan ji") per language."""
    return languages.voice_kit(language)


# ---------------------------------------------------------------- Twilio (real phone call)
PUBLIC_URL = os.getenv("PUBLIC_URL", "").rstrip("/")


def twiml(agent: Agent, text: str) -> Response:
    s = agent.s
    voice = languages.twilio_voice(s.language)
    loc = languages.locale(s.language)
    say_lang = "-".join(voice.split(".")[-1].split("-")[:2])  # the voice's own language (Assamese is read by bn-IN)
    say = f'<Say voice="{voice}" language="{say_lang}">{escape(languages.for_speech(text, s.language))}</Say>' if text else ""
    if s.ended:
        transfer = os.getenv("HUMAN_TRANSFER_NUMBER")
        if s.outcome == "escalated" and transfer:
            body = f"{say}<Dial>{escape(transfer)}</Dial>"
        else:
            body = f"{say}<Hangup/>"
    else:
        action = escape(f"/twilio/gather?call_id={s.call_id}")
        hints = escape("Parachute, Saffola, Saffola Gold, Livon, Set Wet, Nihar, oats, darjan, peti, litre, ml")
        body = (f'<Gather input="speech" language="{loc}" speechTimeout="auto" action="{action}" '
                f'method="POST" hints="{hints}" actionOnEmptyResult="true">{say}</Gather>')
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>', media_type="application/xml")


@app.post("/twilio/voice")
async def twilio_voice(request: Request):
    """Twilio fetches this when the call is answered."""
    call_id = request.query_params.get("call_id")
    if not (call_id and db.session_peek(call_id)):  # inbound call to the Twilio number: use the demo retailer
        call_id = new_session(os.getenv("DEMO_RETAILER_ID", "R003"), "phone").s.call_id
    with call_turn(call_id) as a:
        text = a.start()
    return twiml(a, text)


@app.post("/twilio/gather")
def twilio_gather(call_id: str, SpeechResult: str = Form(""), Confidence: Optional[float] = Form(None)):
    silent = not SpeechResult.strip()
    with call_turn(call_id) as a:
        text = a.no_reply() if silent else a.reply(SpeechResult, Confidence)
    return twiml(a, text)


class DialReq(BaseModel):
    retailer_id: str
    to: Optional[str] = None


@app.post("/api/twilio/call")
def twilio_call(req: DialReq):
    """Place a real outbound call (Twilio trial: only to your verified number)."""
    from twilio.rest import Client

    sid, token, from_ = (os.getenv(k) for k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER"))
    to = req.to or os.getenv("DEMO_PHONE_NUMBER")
    if not all([sid, token, from_, to, PUBLIC_URL]):
        raise HTTPException(400, "Set TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN, TWILIO_FROM_NUMBER, DEMO_PHONE_NUMBER "
                                 "and PUBLIC_URL (ngrok) in .env")
    a = new_session(req.retailer_id, "phone")
    call = Client(sid, token).calls.create(to=to, from_=from_, url=f"{PUBLIC_URL}/twilio/voice?call_id={a.s.call_id}")
    return {"call_id": a.s.call_id, "twilio_sid": call.sid, "to": to}
