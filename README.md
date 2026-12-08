# AI Telecalling Agent for General Trade (prototype)

A voice sales agent that calls a General Trade retailer, identifies them, speaks their language,
recommends products from their purchase history, checks distributor stock, captures and validates
an order, reads it back for explicit confirmation, and writes a structured order record. It also
handles callbacks, complaints, do-not-call requests, escalation to a human and market insights.

All data comes from the synthetic workbook `Marico_Synthetic_Data.xlsx`.

**Documents**
* [docs/SOLUTION.md](docs/SOLUTION.md): architecture, scale-up to 5 lakh outlets a day, business logic, business impact, roadmap (deliverables B–E)
* [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md): live demo walkthrough, including the six surprise scenarios

## Run it

```bash
python3 -m venv .venv && .venv/bin/pip install fastapi "uvicorn[standard]" openai openpyxl python-dotenv twilio python-multipart
cp .env.example .env          # add free keys: Groq (https://console.groq.com/keys) and/or Gemini (https://aistudio.google.com/apikey)
.venv/bin/uvicorn app.server:app --port 8000
```

Open http://localhost:8000 in **Chrome**. Pick a retailer, press **Call**, and speak (or type).

Other entry points:

| Command | What it does |
|---|---|
| `.venv/bin/python scripts/chat.py R003` | Text-only call in the terminal |
| `.venv/bin/python scripts/test_rules.py` | Offline checks of the hard business rules (no LLM) |
| `.venv/bin/python scripts/run_scenarios.py [CS03 ...]` | Plays the workbook's call scenarios against the live agent; report in `outputs/scenario_report.md` |

## Real phone calls (Twilio trial)

1. Create a Twilio trial account, verify your own mobile number, get a Twilio number.
2. Enable voice calling to your country in *Voice → Settings → Geo permissions*.
3. Expose the server: `ngrok http 8000`, put the https URL in `PUBLIC_URL`.
4. Fill `TWILIO_*` and `DEMO_PHONE_NUMBER` in `.env`, restart the server.
5. Place a call: `curl -X POST localhost:8000/api/twilio/call -H 'content-type: application/json' -d '{"retailer_id":"R003"}'`

Twilio's speech recognition and Google voices handle STT/TTS in the retailer's language.
Trial calls start with a short Twilio notice and can only reach verified numbers (consent-based, as the brief requires).

## How it is built

```
Browser (Web Speech STT/TTS)  ─┐
                               ├─> FastAPI (app/server.py) ─> Agent (app/agent.py) ─> LLM (Gemini/Groq/OpenAI)
Twilio phone call (Gather/Say) ─┘                                   │ tool calls
                                                                    v
                    Tools + rules (app/tools.py) ── Recommender (app/recommender.py) ── Data (app/data.py, xlsx)
                                                                    │
                                          outputs/orders.jsonl, orders.csv, tasks.jsonl, calls.jsonl
```

**Design principle: the LLM talks, the code decides.** Stock limits, SKU validity, whole-number
quantities, pricing, "read back before confirm", "no private data before identity is verified" and
do-not-call are enforced in code, so the model cannot break them even if it misbehaves.

| File | Responsibility |
|---|---|
| `app/data.py` | Loads the workbook; stock allocation on confirmed orders |
| `app/recommender.py` | When to call, what/how much to recommend, cross-sell, out-of-stock alternatives |
| `app/tools.py` | Call session state and the 12 tools the agent can use, with validation |
| `app/agent.py` | System prompt and tool-calling loop; checks that claimed actions were really done |
| `app/llm.py` | Provider-agnostic client with model fallback chain (survives 503 / 429 on free tiers) |
| `app/languages.py` | Language to speech-locale / voice mapping |
| `app/server.py` | Web simulator API, Twilio webhooks, records API |

## Outputs

* `outputs/orders.jsonl` / `orders.csv`: confirmed orders (also in the app's **Orders & tasks** tab, with a CSV download) (retailer, distributor, SKU, quantity, unit price, value, confirmation status)
* `outputs/tasks.jsonl`: callbacks, complaints, escalations, do-not-call, market insights, wrong contacts
* `outputs/calls.jsonl`: one record per call with outcome and full transcript

## Data notes

* README sheet says 100 inventory rows and 20 scenarios; the workbook has 200 inventory rows and 19 scenarios.
* "As of" date is derived from `Order_Date + Days_Since_Last_Order` (2026-11-20).
* Odia and Assamese have no reliable speech support on the free stack: the agent greets in Hindi and offers English.
* No box / carton conversions exist in the data, so the agent always asks how many pieces a "box" is.
