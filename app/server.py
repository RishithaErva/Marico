"""FastAPI app: browser call simulator + Twilio voice webhooks + data/records APIs.

Run:  .venv/bin/uvicorn app.server:app --reload --port 8000
"""
from __future__ import annotations

import logging
import os
import threading
from typing import Dict, Optional
from xml.sax.saxutils import escape

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel

from . import languages, records
from .agent import Agent
from .data import ROOT, get_store
from .llm import load_dotenv  # noqa: F401  (ensures .env is loaded)
from .recommender import call_priority, daily_call_plan
from .tools import CallSession

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
app = FastAPI(title="Marico AI Telecaller")
store = get_store()
SESSIONS: Dict[str, Agent] = {}
_locks: Dict[str, threading.Lock] = {}


def session_state(a: Agent) -> dict:
    s = a.s
    return {
        "call_id": s.call_id, "retailer_id": s.retailer.retailer_id, "language": s.language,
        "locale": languages.locale(s.language), "identity_verified": s.identity_verified,
        "order": a.tools._lines(), "order_id": s.confirmed_order_id, "ended": s.ended, "outcome": s.outcome,
        "events": s.events, "transcript": s.transcript,
    }


def new_session(retailer_id: str, channel: str, override_dnc: bool = False) -> Agent:
    r = store.retailer(retailer_id)
    if not r:
        raise HTTPException(404, f"Unknown retailer {retailer_id}")
    if r.do_not_call and not override_dnc:
        raise HTTPException(409, f"{r.retailer_id} ({r.name}) is flagged Do-Not-Call. The agent will not dial.")
    try:
        agent = Agent(CallSession(retailer=r, channel=channel))
    except RuntimeError as e:  # e.g. missing API key
        raise HTTPException(500, str(e))
    SESSIONS[agent.s.call_id] = agent
    _locks[agent.s.call_id] = threading.Lock()
    return agent


def get_agent(call_id: str) -> Agent:
    a = SESSIONS.get(call_id)
    if not a:
        raise HTTPException(404, "Unknown or expired call")
    return a


# ---------------------------------------------------------------- web simulator + data APIs
@app.get("/")
def index():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/api/retailers")
def retailers():
    out = []
    for r in store.retailers.values():
        p = call_priority(store, r)
        out.append({"retailer_id": r.retailer_id, "name": r.name, "city": r.city, "language": r.language,
                    "speech_language": languages.resolve(r.language), "segment": r.segment,
                    "outlet_type": r.outlet_type, "distributor_id": r.distributor_id,
                    "calling_window": r.calling_window, "do_not_call": r.do_not_call,
                    "decision": p["decision"], "reason": p["reason"], "priority_score": p["priority_score"]})
    return out


@app.get("/api/plan")
def plan():
    return {"as_of": store.as_of.isoformat(), "plan": daily_call_plan(store)}


@app.get("/api/records/{kind}")
def get_records(kind: str):
    if kind not in ("orders", "tasks", "calls"):
        raise HTTPException(404)
    return records.read(kind)


@app.get("/api/export/orders.csv")
def export_orders():
    path = records.OUT / "orders.csv"
    if not path.exists():
        raise HTTPException(404, "No orders yet")
    return FileResponse(path, media_type="text/csv", filename="orders.csv")


class StartReq(BaseModel):
    retailer_id: str
    override_dnc: bool = False


class SayReq(BaseModel):
    text: str
    confidence: Optional[float] = None


AI_DOWN = ("The AI service is unavailable right now (free-tier quota used up or provider overloaded). "
           "Add a GROQ_API_KEY to .env as a backup and restart, or try again later.")


def _ai_error(e: Exception) -> HTTPException:
    logging.getLogger("server").error("LLM failure: %s", str(e)[:300])
    quota = "quota" in str(e).lower() or "429" in str(e)
    return HTTPException(503, AI_DOWN if quota else f"AI service error: {str(e)[:200]}")


@app.post("/api/calls")
def start_call(req: StartReq):
    a = new_session(req.retailer_id, "web", req.override_dnc)
    with _locks[a.s.call_id]:
        try:
            text = a.start()
        except Exception as e:  # noqa: BLE001  (provider errors must not crash the call UI)
            SESSIONS.pop(a.s.call_id, None)
            raise _ai_error(e)
    return {"reply": text, **session_state(a)}


@app.post("/api/calls/{call_id}/say")
def say(call_id: str, req: SayReq):
    a = get_agent(call_id)
    with _locks[call_id]:
        n_msgs, n_tr = len(a.s.messages), len(a.s.transcript)
        try:
            text = a.reply(req.text, req.confidence)
        except Exception as e:  # noqa: BLE001
            # roll back this turn so the retailer can simply repeat it once the AI is back
            del a.s.messages[n_msgs:]
            del a.s.transcript[n_tr:]
            raise _ai_error(e)
    return {"reply": text, **session_state(a)}


@app.post("/api/calls/{call_id}/end")
def end_call(call_id: str):
    """Hang up. Works without the AI, so a call can always be closed."""
    a = get_agent(call_id)
    with _locks[call_id]:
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


@app.get("/api/tts")
async def tts(text: str, language: str = "Hindi"):
    """Neural TTS for the browser simulator, streamed so playback starts as soon as the first
    audio arrives. Indian-language speech then doesn't depend on the viewer's browser voices;
    the page falls back to browser speech on error."""
    import edge_tts

    text = text.strip()[:1500]
    if not text:
        raise HTTPException(400, "empty text")
    key = (text, languages.resolve(language))
    if key in _tts_cache:
        return Response(_tts_cache[key], media_type="audio/mpeg")

    async def gen():
        audio = bytearray()
        async for chunk in edge_tts.Communicate(text, languages.edge_voice(language), rate="+8%").stream():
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


# ---------------------------------------------------------------- Twilio (real phone call)
PUBLIC_URL = os.getenv("PUBLIC_URL", "").rstrip("/")


def twiml(agent: Agent, text: str) -> Response:
    s = agent.s
    voice = languages.twilio_voice(s.language)
    loc = languages.locale(s.language)
    say = f'<Say voice="{voice}" language="{loc}">{escape(text)}</Say>' if text else ""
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
    if call_id and call_id in SESSIONS:
        a = SESSIONS[call_id]
    else:  # inbound call to the Twilio number: use the demo retailer
        a = new_session(os.getenv("DEMO_RETAILER_ID", "R003"), "phone")
    with _locks[a.s.call_id]:
        text = a.start()
    return twiml(a, text)


@app.post("/twilio/gather")
def twilio_gather(call_id: str, SpeechResult: str = Form(""), Confidence: Optional[float] = Form(None)):
    a = get_agent(call_id)
    silent = not SpeechResult.strip()
    with _locks[call_id]:
        if silent:
            a.s.__dict__.setdefault("_silences", 0)
            a.s._silences += 1
            if a.s._silences >= 3:
                a.tools.run("end_call", {"outcome": "callback_scheduled", "summary": "No response from retailer"})
                a.tools.run("schedule_callback", {"when": "next calling window", "reason": "no response on call"})
                return twiml(a, "")
            text = a.reply("(no response - the retailer is silent)")
        else:
            a.s.__dict__["_silences"] = 0
            text = a.reply(SpeechResult, Confidence)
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
