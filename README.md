# AI Telecalling Agent for General Trade

An AI sales rep that phones General Trade retailers in their own language. It recommends a reorder
from the shop's purchase history and the distributor's live stock, offers one relevant cross-sell, reads
the order back, and places it only after a clear "yes". The confirmed order is stored as an OMS-ready
record; complaints, call-backs and escalations become CRM tasks.

Built for the *Marico AI-Powered General Trade Telecalling* challenge, on the synthetic workbook
supplied with it (`Marico_Synthetic_Data.xlsx`).

🎥 **[Watch the demo video](https://drive.google.com/file/d/1STveda9upnc43MOf03_C54DRVjQJU2sb/view?usp=sharing).** One call that handles a complaint
and escalation, boxes instead of pieces, an out-of-stock item, a stock limit, a language switch and a
quantity change, then the Insights and Orders & tasks screens and the multi-server concurrency test.

**Design principle: the LLM talks, the code decides.** The model handles the conversation. Stock,
quantities, prices, units, the cross-sell choice, the read-back and the final "yes" are checked in
Python before anything is written.

## Features

- **11 languages**: Hindi, English, Marathi, Gujarati, Bengali, Assamese, Odia, Tamil, Telugu, Kannada
  and Malayalam. The retailer can switch language mid-call.
- **Daily call plan**: which shops are due today, ranked by how overdue they are × expected order value.
  Do-not-call shops are skipped.
- **Recommendations** from purchase history and live distributor stock. Quantities are always capped by
  available stock, and out-of-stock items get an in-stock alternative.
- **Order state management**: changes replace quantities, never add to them. Every change forces a
  fresh read-back, and box or carton quantities must be given in pieces.
- **Exceptions**: complaints, call-back requests (with reminders), discount demands, requests for a
  human, wrong person, do-not-call, unclear speech, and competitor intel.
- **Many servers, one database**: stock held during a live call can't be oversold, a call can continue
  on any server process, and a shop can't be dialled twice.
- **Browser call console** with voice (speech-to-text and text-to-speech), a live order receipt,
  post-call summary, Orders & tasks, and an Insights dashboard. Real phone calls via Twilio are optional.

## Architecture

```
Retailer ── voice ──▶ Speech-to-text (Chrome Web Speech / Twilio)
                          │
                          ▼
                 Conversation agent (app/agent.py)
                 LLM: Groq gpt-oss-120b ⇄ Gemini (automatic failover)
                          │  tool calls (12 tools)
                          ▼
     Tools + guardrails (app/tools.py, app/understanding.py)
     ├─ Recommendation engine (app/recommender.py): due shops, quantity, cross-sell
     ├─ Stock check + holds  ──┐
     ├─ Order / CRM records  ──┼──▶ SQLite (WAL), shared by all server processes
     └─ Call state           ──┘
                          │
                          ▼
     Reply ──▶ Text-to-speech (Edge neural voices; Azure for Assamese / Odia) ──▶ Retailer
```

The full architecture, business logic and the plan for 5 lakh outlets a day are in
[docs/SOLUTION.md](docs/SOLUTION.md).

## Quick start

**Needs:** Python 3.9+, Google Chrome (for the microphone), internet access, and a free API key from
[Groq](https://console.groq.com/keys). A [Gemini](https://aistudio.google.com/apikey) key is optional
but recommended as the automatic backup.

```bash
git clone https://github.com/RishithaErva/Marico.git
cd Marico
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt      # Windows: .venv\Scripts\pip install -r requirements.txt
cp .env.example .env                           # then add your keys (see Configuration)
.venv/bin/uvicorn app.server:app --port 8000
```

Open <http://localhost:8000> in Chrome, pick **R003 · Friends Provisions**, press **Call** and answer as
the retailer, by voice or by typing. On first start the server builds `data/marico.db` from the
workbook.

## Configuration

All settings live in `.env`. Copy `.env.example`; **never commit `.env`** (it is in `.gitignore`).

| Variable | Required | Purpose |
|---|---|---|
| `LLM_PROVIDER` | yes | `gemini` (default) or `groq`. Every other provider with a key becomes the automatic backup |
| `GROQ_API_KEY` | yes* | Groq key (*or `GEMINI_API_KEY`; at least one is needed) |
| `GEMINI_API_KEY` | recommended | Gemini key, the backup provider |
| `AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION` | optional | Native Assamese and Odia voices (Azure free F0 tier). Without them, Assamese uses the Bengali voice and Odia shops are called in Hindi |
| `SERVER_NAME` | optional | A label for this server process, shown when you hover the AI chip |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`, `DEMO_PHONE_NUMBER`, `PUBLIC_URL`, `DEMO_RETAILER_ID` | optional | Real phone calls (see below) |

## Running several servers

All server processes share one SQLite database, so you can run as many as you like:

```bash
SERVER_NAME=server-A .venv/bin/uvicorn app.server:app --port 8000
SERVER_NAME=server-B .venv/bin/uvicorn app.server:app --port 8001
# or several worker processes behind one port
.venv/bin/uvicorn app.server:app --port 8000 --workers 4
```

The processes must be on one machine because they share a file. Across machines, replace SQLite with
Postgres (see [docs/SOLUTION.md](docs/SOLUTION.md)).

## Real phone calls (optional)

1. Create a Twilio trial account, verify your own mobile number and get a trial number.
2. Enable your country under *Voice → Settings → Geo permissions*.
3. Run `ngrok http 8000` and put the `https://…` address in `PUBLIC_URL`. Fill in the other Twilio
   variables, then restart the server.
4. Place the call:
   `curl -X POST localhost:8000/api/twilio/call -H 'content-type: application/json' -d '{"retailer_id":"R003"}'`

A trial account can only call verified numbers, which keeps the demo consent-based.

## Tests

| Command | What it checks | AI quota |
|---|---|---|
| `.venv/bin/python scripts/test_rules.py` | 39 hard business rules: stock caps, units, read-back gate, do-not-call, call-backs, no-reply and more | none |
| `.venv/bin/python scripts/concurrency_test.py --servers 3` | 18 checks with several server processes on one database: no overselling, holds, shared calls | none |
| `.venv/bin/python scripts/run_scenarios.py [CS01 CS04 …]` | The workbook's 19 call scenarios played against the live agent, on a throwaway database. Writes `outputs/scenario_report.md` | yes |

For testing by hand, [docs/TEST_CONVERSATIONS.md](docs/TEST_CONVERSATIONS.md) has every case as a
turn-by-turn conversation; [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) is the live-demo script.

### Utilities

| Command | What it does |
|---|---|
| `.venv/bin/python scripts/chat.py R003` | A text-only call in the terminal |
| `.venv/bin/python scripts/reset_db.py` | Restores stock and master data from the workbook (stop the server first). Keeps orders, tasks and calls |
| `.venv/bin/python scripts/reset_db.py --all` | The same, and also deletes all orders, tasks and calls |

## Project structure

```
app/
  server.py         FastAPI: call console API, records, insights, TTS, Twilio webhooks
  agent.py          Conversation agent: prompt, tool-calling loop, reply guards
  tools.py          Call state and the 12 tools the LLM may call (stock, order, CRM, language…)
  understanding.py  Deterministic checks on what the retailer said (yes/no, units, packs, numbers)
  recommender.py    Call plan, reorder quantities, cross-sell, out-of-stock alternatives
  data.py           Master data (retailers, products, stock, history) loaded from SQLite
  db.py             SQLite schema, workbook import, stock holds, shared call sessions
  records.py        Orders, CRM tasks and call logs
  llm.py            OpenAI-compatible client with provider and model failover
  languages.py      Speech locales and voices per language
static/index.html   The browser call console (single file)
scripts/            Tests, scenario runner, terminal chat, database reset
docs/               Solution write-up, decks, demo script, detailed notes
data/               SQLite database (created on first run, not committed)
outputs/            Scenario report and exports (not committed)
```

## Documentation

| Document | Contents |
|---|---|
| [docs/SOLUTION.md](docs/SOLUTION.md) | Architecture, tech stack, scaling to 5 lakh outlets a day, business logic, impact, roadmap |
| [docs/Solution_Presentation.pdf](docs/Solution_Presentation.pdf) | Solution deck, 5 slides |
| [docs/Scalability_Approach.pdf](docs/Scalability_Approach.pdf) | Scalability deck, 3 slides |
| [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md) | Live demo script and every test case, with expected results |
| [docs/TEST_CONVERSATIONS.md](docs/TEST_CONVERSATIONS.md) | Every test as a turn-by-turn conversation: what to say, what the agent should say, what to check |
| [docs/DETAILS.md](docs/DETAILS.md) | In-depth notes: how each part works, design decisions, guardrails |

## Troubleshooting

| Problem | Fix |
|---|---|
| "AI service unavailable" or a long wait | Free-tier rate limit. The app fails over by itself; wait 20–30 s and press Enter to resend. Adding both keys helps |
| Microphone doesn't work | Use Chrome or Edge and allow the microphone, or type instead |
| It cuts you off mid-sentence | ⚙ → *Wait after I stop talking* → 2–3 s |
| The agent interrupts itself | Use headphones, or turn off ⚙ → *Barge-in* |
| Stock looks used up after testing | Stop the server, run `scripts/reset_db.py`, start again |
| A do-not-call shop won't dial | Intended. ⚙ → *Override do-not-call* for testing |
| Two call windows open and neither hears you | Chrome lets only one window use speech recognition at a time. Click into the window you want to talk in; the other shows "Mic paused" until you click it |
| "… is already on a live call" | A call from a closed tab is still open. Reloading the page hangs it up; otherwise it clears by itself after 5 minutes without activity |
| Changes don't show | Restart the server and hard-refresh (Cmd/Ctrl+Shift+R) |
