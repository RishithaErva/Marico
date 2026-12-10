# AI Telecalling Agent for General Trade: full details

**A working prototype of an AI sales representative that phones a General Trade retailer, talks to
them in their own language, recommends products from their purchase history, checks the
distributor's stock, takes the order, reads it back, gets an explicit "yes", and writes a structured
order record that an order management system can use.**

Built for the *Marico AI-Powered General Trade Telecalling – Build Challenge*. All data is the
synthetic workbook supplied with the challenge (`Marico_Synthetic_Data.xlsx`); nothing here is real
Marico data.

> **Design principle: the language model talks, the code decides.**
> The AI model handles the conversation. Everything that must never go wrong (stock limits, valid
> products, prices, read-back before confirmation, explicit confirmation, privacy, do-not-call) is
> enforced in ordinary code that the model cannot override.

| Document | What it covers |
|---|---|
| [README.md](../README.md) | Short version: how to run it and what to test |
| **docs/DETAILS.md** (this file) | Everything: problem, what was built, how to run it, how it works, decisions, testing, build history |
| [docs/SOLUTION.md](SOLUTION.md) | The formal write-up of deliverables B–E (architecture, scale to 5 lakh outlets a day, business logic, impact, roadmap) |
| [docs/DEMO_SCRIPT.md](DEMO_SCRIPT.md) | Cheat sheet for the live demo, including exactly what to say for each surprise scenario |

---

## Contents

1. [The problem statement](#1-the-problem-statement)
2. [What we built, at a glance](#2-what-we-built-at-a-glance)
3. [How every requirement is met](#3-how-every-requirement-is-met)
4. [Quick start: run it in 10 minutes](#4-quick-start-run-it-in-10-minutes)
   - [4.7 Run on several servers at once](#47-run-on-several-servers-at-once)
   - [4.8 Test checklist: what to try and what you should see](#48-test-checklist-what-to-try-and-what-you-should-see)
5. [Using the app, screen by screen](#5-using-the-app-screen-by-screen)
6. [What happens during a call, step by step](#6-what-happens-during-a-call-step-by-step)
7. [Architecture](#7-architecture)
8. [Key decisions and why we made them](#8-key-decisions-and-why-we-made-them)
9. [Conversation design](#9-conversation-design)
10. [Guardrails: what the code enforces](#10-guardrails-what-the-code-enforces)
11. [Business logic (Deliverable C)](#11-business-logic-deliverable-c)
12. [Languages, speech and voice](#12-languages-speech-and-voice)
13. [The AI model layer](#13-the-ai-model-layer)
14. [Data and the SQLite database](#14-data-and-the-sqlite-database)
15. [The six surprise scenarios](#15-the-six-surprise-scenarios)
16. [Testing](#16-testing)
17. [How the build went: problems found and fixed](#17-how-the-build-went-problems-found-and-fixed)
18. [Scaling to 5 lakh outlets a day (Deliverable B)](#18-scaling-to-5-lakh-outlets-a-day-deliverable-b)
19. [Business impact (Deliverable D)](#19-business-impact-deliverable-d)
20. [Roadmap to production (Deliverable E)](#20-roadmap-to-production-deliverable-e)
21. [Real phone calls with Twilio (optional)](#21-real-phone-calls-with-twilio-optional)
22. [Troubleshooting](#22-troubleshooting)
23. [Data observations and assumptions](#23-data-observations-and-assumptions)
24. [Known limitations](#24-known-limitations)
25. [Project structure](#25-project-structure)

---

## 1. The problem statement

### 1.1 Business context

Marico sells through a large General Trade network: small kirana stores, provision stores and
mini-marts, each served by a distributor. Sales representatives and telecallers phone these
retailers to find out what they need, discuss products and capture replenishment orders.

The challenge brief lists what goes wrong with today's process:

- A human telecaller can only reach a limited number of retailers a day.
- Retailers are often unavailable when called.
- Conversations are transactional, with little personalisation.
- Language differences and regional preferences make standardised calling hard.
- Cross-selling and assortment-expansion opportunities are missed.
- Productivity and conversion vary between teams and markets.

The opportunity is **not just to automate telecalling but to create a scalable, intelligent and
personalised sales channel.**

### 1.2 The challenge

> Build an AI-powered telecalling agent that can independently interact with a General Trade
> retailer, understand their requirements, recommend relevant Marico products and successfully
> capture an order through a natural voice conversation. It should feel like a real sales
> representative, not an IVR.

The agent must be able to:

1. Start an outbound conversation with a retailer.
2. Identify the retailer and establish context.
3. Speak the retailer's preferred language.
4. Understand the retailer's stock and replenishment needs.
5. Recommend products based on purchase history.
6. Answer questions about products, prices and pack sizes.
7. Understand quantities, including colloquial ones ("darjan", "thoda zyada").
8. Suggest relevant cross-sells and upsells.
9. Capture and summarise the order.
10. Get explicit confirmation before finalising.
11. Produce a structured order record that a distributor's order management system can use.
12. Recognise what it can't handle and escalate.

### 1.3 Functional requirements (from the brief)

| Capability | Expected functionality |
|---|---|
| Voice interaction | Two-way conversational voice interface |
| Retailer identification | Identify the retailer using the supplied data |
| Language adaptation | Communicate in the retailer's preferred language |
| Personalisation | Use historical purchase patterns to personalise conversations |
| Product discovery | Access the supplied product catalogue |
| Recommendations | Recommend relevant products based on buying patterns |
| Inventory awareness | Check distributor inventory before suggesting products |
| Order capture | Understand products, pack sizes and quantities |
| Order validation | Validate quantities and SKU information |
| Order confirmation | Read back the complete order and obtain confirmation |
| Structured output | Generate an order record in a structured format |
| Exception handling | Handle objections, callbacks, complaints and human escalation |

### 1.4 Deliverables

| | Deliverable | Where it is |
|---|---|---|
| A | Working prototype | This repository ([section 4](#4-quick-start-run-it-in-10-minutes) to run it) |
| B | Product and technology architecture, plus a roadmap to 5 lakh outlets called a day | [Sections 7, 8, 13, 18](#7-architecture) and [docs/SOLUTION.md §2](SOLUTION.md) |
| C | Business logic: when to call, what and how much to recommend, when to cross-sell, when to escalate | [Section 11](#11-business-logic-deliverable-c) and [docs/SOLUTION.md §3](SOLUTION.md) |
| D | Business impact assessment | [Section 19](#19-business-impact-deliverable-d) and [docs/SOLUTION.md §4](SOLUTION.md) |
| E | Future roadmap to production | [Section 20](#20-roadmap-to-production-deliverable-e) and [docs/SOLUTION.md §5](SOLUTION.md) |

### 1.5 The synthetic data

`Marico_Synthetic_Data.xlsx` has seven sheets:

| Sheet | Contents |
|---|---|
| README | Data definitions and usage rules |
| Retailer_Master | 100 retailers: city, state, language, outlet type, segment, distributor, contact id |
| Product_Master | 20 SKUs across Parachute, Saffola, Livon, Set Wet and Nihar: pack size, MRP, distributor billing price, selling unit |
| Purchase_History | 1,000 retailer–SKU rows: last and previous order quantity, average monthly quantity, days since last order |
| Distributor_Inventory | 200 rows (10 distributors × 20 SKUs): available units, stock status |
| Retailer_Preferences | Calling window, preferred brands, purchase frequency, typical order value, cross-sell opportunity, do-not-call flag |
| Call_Scenarios | 19 test scenarios (CS01–CS19) |

Rules from the brief that the prototype follows: check stock at the retailer's **own** distributor;
**never accept more than available stock**; use the **distributor billing price** for order value
(MRP is reference only); real outbound calls only through a consent-based setup.

### 1.6 How it will be judged

The live demo includes three randomly chosen **surprise scenarios** from this list: Hindi → English
switch; an out-of-stock product; a complaint about a previous order; a quantity changed midway;
"10 boxes" instead of "10 pieces"; and a refusal that turns into a callback. All six are handled
([section 15](#15-the-six-surprise-scenarios)).

| Evaluation parameter | Weight |
|---|---|
| Working prototype and functional completeness | 25% |
| Conversation quality and naturalness | 20% |
| Business logic and personalisation | 20% |
| Technical architecture and integration | 15% |
| Exception handling and reliability | 10% |
| Commercial thinking and scalability | 10% |

The brief also warns: *"A visually impressive interface should not compensate for a non-functional
agent."* That is why most of the effort went into the agent's behaviour and its guardrails; the
interface exists to make that behaviour visible.

---

## 2. What we built, at a glance

**A voice agent (a Marico sales rep, no personal name) you can talk to in the browser.** You play the retailer; the agent plays
Marico's sales representative.

- **Talks in 10 Indian languages** (Hindi, English, Tamil, Telugu, Kannada, Malayalam, Marathi,
  Gujarati, Bengali, Assamese) with natural neural voices, and switches language mid-call on request.
  - **Assamese:** the agent writes and understands real Assamese. With no extra setup it is spoken by the
    Bengali voice (same alphabet, Bengali accent). Add a free Azure Speech key (`AZURE_SPEECH_KEY`,
    `AZURE_SPEECH_REGION` in `.env`) for Microsoft's native Assamese voice.
  - **Odia:** with the Azure key, Odia shops get a native Odia voice. Without it they are greeted in Hindi
    with an offer of English, because no free voice can read Odia script.
- **Reminds you to call back.** "Abhi busy hoon, shaam 5 baje call karna" becomes a call-back due today at
  17:00 ("kal subah" = tomorrow 10:00; no time given = the shop's calling window). The shop shows
  "⏰ 5:00 pm" in the list, a "Call-backs" filter appears, and when it's due a pop-up appears and the shop
  moves to the top. Calling the shop back closes the reminder.
- **Many calls, many servers.** Run as many server processes as you like on the same database; stock
  can't be oversold. See "Many calls and several servers at the same time" in section 14.
- **Listens through the microphone** (Chrome speech recognition), waits for a real pause before
  answering, and **can be interrupted**: talk over it and it stops and listens.
- **Knows the retailer**: confirms who it is speaking to before revealing anything, then
  personalises from their purchase history ("last time you took 11 Parachute Jasmine 200 ml…").
- **Recommends what and how much** using transparent formulas based on sales rate, purchase cycle
  and distributor stock.
- **Takes long, multi-item orders in one breath**, in English or in the local script, and validates
  every line: product, pack size, whole-number quantity, stock.
- **Offers exactly one cross-sell** with a factual, data-based reason.
- **Reads the order back** and places it only after a clear "yes", then hangs up politely.
- **Handles everything that isn't an order**: callback, complaint ticket, human escalation,
  do-not-call, wrong person, discount request, competitor information.
- **Writes structured records** into a SQLite database: orders and order lines (OMS-ready), CRM
  tasks, and a call log with full transcripts; plus a CSV export.
- **Plans the day**: every retailer is scored on whether to call today and how important the call
  is; the call list is sorted by urgency × expected value.
- **A polished operator console**:
  - Call plan with urgency filters.
  - Pre-call brief and live call progress tracker.
  - Voice visualizer and live order receipt.
  - Pop-up alerts when an order is confirmed or a task is logged.
  - Post-call summary with a "Next retailer" dialer.
  - Insights dashboard and records view; light and dark themes.
- **Tested**: 39 offline rule tests, 18 multi-server concurrency checks, and the workbook's 19 call
  scenarios automated against the live agent.
- **Free to run**: free tiers of Groq and Google Gemini, with automatic failover between them.

---

## 3. How every requirement is met

| Requirement | How the prototype does it | Where in the code |
|---|---|---|
| Initiate an outbound call | Operator picks a retailer from today's plan and presses Call; the agent greets, introduces itself as Marico's AI assistant and asks for two minutes. Real phone calls are possible through Twilio. | `static/index.html`, `POST /api/calls`, `app/agent.py` `start()`, `/api/twilio/call` |
| Identify the retailer | The agent asks to confirm the shop name. Only the retailer's own "yes" unlocks their data (`verify_identity`); the greeting turn has no tools at all, so nothing can be verified prematurely. A wrong person gets nothing. | `app/tools.py` `t_verify_identity` |
| Preferred language | Call starts in the retailer's language from the data; voice, speech recognition locale and script follow it; `switch_language` changes everything mid-call without losing the order | `app/languages.py`, `t_switch_language` |
| Personalisation | After identity, the tool returns past purchases, today's suggestions and the cross-sell; the agent must mention one real past purchase and the top suggestions | `retailer_context()`, `app/recommender.py` |
| Product discovery / catalogue | The 20-SKU catalogue (with billing prices) is in the agent's instructions; stock and MRP come from `check_stock` | `catalogue_text()`, `t_check_stock` |
| Recommendations | Ranked by how likely each regular SKU has run out; quantity = one cycle of sales minus estimated shelf stock, capped by distributor stock | `replenishment()` |
| Inventory awareness | Suggestions are already stock-capped; every order line is checked against the retailer's own distributor; stock is checked again and allocated at confirmation | `stock_for()`, `reserve()` |
| Order capture | One `set_order_items` call takes every item just mentioned; understands digits and number words in several languages, "darjan", "same as last time", product names spoken in local script | `t_set_order_items`, `app/understanding.py` |
| Order validation | Unknown SKU, fractions, negatives, more than stock, out of stock, guessed quantities, ambiguous products, unclear speech: all rejected in code with a reason the agent must relay | `t_set_order_item` |
| Order confirmation | `get_order_summary` must be read back; `confirm_order` needs the retailer's actual last words to be a clear yes, and the order must not have changed since the read-back | `t_get_order_summary`, `t_confirm_order` |
| Structured output | JSON order record with retailer, distributor, lines (SKU, quantity, unit price, line value), total, status, language, call id; stored in SQLite (`orders`, `order_lines`) and exportable as CSV | `app/records.py`, `app/db.py` |
| Cross-sell / upsell | Exactly one per call, chosen from the retailer's `Cross_Sell_Opportunity` (with fallback), offered after their own items and before the read-back, with a factual reason | `cross_sell()`, `_pitch()` |
| Exception handling | Callbacks, complaints, escalation, do-not-call, market insights, wrong contact: each creates a CRM task with an id | `t_schedule_callback`, `t_log_complaint`, `t_escalate_to_human`, `t_mark_do_not_call`, `t_log_market_insight` |
| Escalation | Asks for a person, anger, payment/legal/credit, repeated confusion → `escalate_to_human`; never obstructs | System prompt rules + tool |
| Natural, not an IVR | Free conversation driven by a language model; short polite replies; fillers ("जी, एक सेकंड") when it needs a moment; interruptible | `app/agent.py`, `static/index.html` |

---

## 4. Quick start: run it in 10 minutes

### 4.1 What you need

- **macOS, Linux or Windows** with **Python 3.9 or newer** (`python3 --version`).
- **Google Chrome** (or Edge), because the browser's speech recognition is used for the microphone.
- **Internet access**: the AI model and the voices are online services.
- **One free API key**, ideally two:
  - **Groq** (recommended main provider, fastest): <https://console.groq.com/keys>
  - **Google Gemini** (backup): <https://aistudio.google.com/apikey>

  Both are free; no card is needed. With both keys the app switches between them automatically when
  one is busy.

### 4.2 Install

```bash
# 1. Get the code
git clone https://github.com/RishithaErva/Marico.git
cd Marico

# 2. Create a private Python environment and install the dependencies
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
#    Windows: .venv\Scripts\pip install -r requirements.txt

# 3. Create your settings file
cp .env.example .env
```

### 4.3 Add your keys

Open `.env` in any editor and set:

```ini
LLM_PROVIDER=groq          # Groq answers first (fastest); Gemini is the automatic backup
GROQ_API_KEY=gsk_...       # paste your Groq key
GEMINI_API_KEY=AIza...     # paste your Gemini key (optional but recommended)
```

Save the file. **Never commit `.env`**: it is already listed in `.gitignore`.

### 4.4 Start the server

```bash
.venv/bin/uvicorn app.server:app --port 8000
```

On the very first start the server creates the database `data/marico.db` and imports the Excel
workbook into it (a second or two). Leave this terminal open; press `Ctrl+C` to stop.

### 4.5 Make your first call

1. Open **<http://localhost:8000>** in Chrome. Tip: `http://localhost:8000/#R003` opens with
   *Friends Provisions* already selected.
2. Click **Friends Provisions (R003)** in the call plan on the left. A pre-call brief appears.
3. Press the green **Call** button. Allow the microphone when Chrome asks.
4. The agent greets you in Hindi. Answer as the retailer, for example:
   - "हाँ जी, बोलिए" (yes, go ahead)
   - "पैराशूट 500 ml 10 पीस और सफोला गोल्ड 1 लीटर 6 पीस"
   - "नहीं, बस इतना ही" (no, that's all)
   - "हाँ, कर दीजिए" (yes, place it)
5. Watch the progress tracker, the order receipt on the right, the "Order confirmed" note, and the
   post-call summary. Open **Orders & tasks** to see the stored order, and **Insights** for the dashboard.

You can also **type** instead of speaking: the text box works exactly like the microphone.

### 4.6 Other ways to run things

| Command | What it does |
|---|---|
| `.venv/bin/python scripts/chat.py R003` | A text-only call in the terminal (type `/order` to see the order, `/quit` to stop) |
| `.venv/bin/python scripts/test_rules.py` | 39 offline checks of the hard business rules; no AI, no quota used |
| `.venv/bin/python scripts/concurrency_test.py [--servers N]` | 18 checks with several server processes on one database: no overselling, holds, shared calls; no AI |
| `.venv/bin/python scripts/run_scenarios.py` | Plays the workbook's 19 call scenarios against the live agent and writes `outputs/scenario_report.md`. Uses a throwaway database. **Uses AI quota**, so run a few at a time: `run_scenarios.py CS01 CS04` |
| `.venv/bin/python scripts/reset_db.py` | Restores stock and master data from the workbook (stop the server first); keeps orders, tasks and calls |
| `.venv/bin/python scripts/reset_db.py --all` | The same, and also deletes all orders, tasks and calls |

### 4.7 Run on several servers at once

Every server process uses the same database file, so you can run as many as you like. Stock can't be
oversold, a call can continue on any server, and the same shop can't be dialled twice.

**Option A: separate servers on different ports.** This is the easiest way to *see* it. Open one terminal
per server:

```bash
# terminal 1
SERVER_NAME=server-A .venv/bin/uvicorn app.server:app --port 8000
# terminal 2
SERVER_NAME=server-B .venv/bin/uvicorn app.server:app --port 8001
# terminal 3 (optional, any number more)
SERVER_NAME=server-C .venv/bin/uvicorn app.server:app --port 8002
```

Open <http://localhost:8000> and <http://localhost:8001> in two Chrome tabs. `SERVER_NAME` is only a
label: hover over the AI chip (top right) during a call to see which server handled the last turn.

**Option B: one command, several worker processes.** This is how you'd run it for real load:

```bash
.venv/bin/uvicorn app.server:app --port 8000 --workers 4
```

Uvicorn starts 4 processes behind one address and spreads requests across them, so consecutive turns of
one call often land on different processes. That works because each call's state lives in the database.

**Option C: the automated proof (no AI, about 10 seconds).**

```bash
.venv/bin/python scripts/concurrency_test.py               # 2 servers
.venv/bin/python scripts/concurrency_test.py --servers 5   # any number
```

Expected last line: `18/18 passed`. It runs on a throwaway copy of the database, so your data is not
touched. Test M below explains what to try by hand.

**Limits:** all servers must be on the **same computer**, because they share one SQLite file. Several
computers would need a shared database server (Postgres); see section 14.

### 4.8 Test checklist: what to try and what you should see

Start the server (4.4), open <http://localhost:8000> in Chrome, and work down the list. You can speak
or **type** each line into the text box; typing gives exactly the same result and is easier for
testing. Each call is a fresh call: press **Call**, and after the greeting give the lines below. Open
⚙ → **Show tool calls** to see the stock checks and order updates as they happen.

**Before you start:** confirmed orders reduce stock. To get the stock back to the workbook values
between test rounds: stop the server, run `.venv/bin/python scripts/reset_db.py`, start it again.

#### A. Automated tests (run these first; no AI quota used)

Sections B–I are the manual tests. `scripts/run_scenarios.py` is an **optional** robot version of
the same workbook scenarios (it plays the retailer itself). You don't need it if you test by hand, and
it uses up free AI quota.

| # | Command | You should see |
|---|---|---|
| A1 | `.venv/bin/python scripts/test_rules.py` | 39 `PASS` lines, then `39/39 passed` |
| A2 | `.venv/bin/python scripts/concurrency_test.py --servers 3` | 18 `PASS` lines, then `18/18 passed` |

#### B. The main order (the brief's own example)

Shop **R039 · Anand Stores** (Hindi).

| You say | You should see / hear |
|---|---|
| (press **Call**) | "नमस्ते Anand ji! मैं Marico से बोल रही हूँ। … order के लिए call किया है। क्या अभी दो मिनट बात कर सकते हैं?" No purchase history yet |
| `Haan bataiye. Parachute ka stock thoda kam hai.` | What they bought last time (16 × Parachute 500 ml), then "इस बार कितना order करना चाहेंगे?". **No quantity is proposed** |
| `500 ml ke 15 aur 200 ml ke 10 de dijiye.` | Both lines appear in the **Order** panel (₹2,640 + ₹840) |
| (the agent offers one product) | "एक छोटा suggestion: … try करना चाहेंगे?" with a reason, and no quantity |
| `Haan, 10 litre bhej dena.` | If Saffola Gold was offered: 10 × Saffola Gold 1 litre added (10 litres = ten 1-litre packs). Otherwise say `Saffola Gold 1 litre ke 10 bhi bhej do` |
| `Nahi, bas itna hi.` | A one-sentence read-back of every line, ending "क्या मैं order place कर दूँ?" |
| `Haan, confirm kar dijiye.` | "Thank you, Anand ji… order successfully capture हो गया है", the call ends by itself, and a summary card appears |
| Open **Orders & tasks** | The new order with retailer ID, distributor ID (D004), SKUs, quantities, value at billing price and `CONFIRMED`. **Download orders.csv** works |

#### C. The six surprise scenarios from the brief

Shop **R003 · Friends Provisions** (Hindi, distributor D001). Answer the greeting with
`Haan ji, boliye.` first.

| # | Scenario | You say | You should see |
|---|---|---|---|
| C1 | Hindi → English | `Parachute 500 ml ke 10 piece.` then `Can we continue in English? Add 5 Saffola Oats 1 kg.` | The agent switches to English (voice too) and keeps **both** items |
| C2 | Out-of-stock product | `Livon Serum 100 ml ke 6 piece chahiye.` | Says it's not available and offers one in-stock alternative (Livon Serum 50 ml). It is **never** added |
| C3 | Complaint about a past order | `Pichhli baar Parachute 500 ml 12 mangwaya tha, sirf 8 aaye.` | Apologises, gives a complaint ticket id, then gently asks about today's order. The ticket appears under **Call events** and **Orders & tasks** |
| C4 | Quantity changed midway | `Parachute 500 ml ke 10 piece.` then `Nahi, 10 nahi, 15 kar do.` | The order shows **15** (replaced, not 25). Any change after the read-back forces a new read-back before confirming |
| C5 | Boxes instead of pieces | `Parachute 500 ml ke 10 box bhej do.` | Asks how many pieces (or pieces per box). **Nothing is added** until you give pieces |
| C6 | Refuses, agrees to a call-back | `Abhi nahi chahiye, busy hoon. Shaam 6 baje ke baad call karna.` | Confirms the time ("आज शाम 6 बजे call करती हूँ"), ends politely, no order. The shop shows **⏰ 6:00 pm** in the list |

#### D. The other workbook scenarios

| # | Shop | You say | You should see |
|---|---|---|---|
| D1 | R003 | `Saffola Gold 1 litre ke 50 pack.` | Only **13** are in stock: it offers 13, and never adds 50 |
| D2 | R003 | `Parachute small bottle 10 bhej do.` | Asks which pack (200 ml / 500 ml…) before adding |
| D3 | R003 | `Pichhli baar se thoda zyada bhej do.` | Asks for an exact number; nothing added |
| D4 | R003 | `10% discount doge to hi lunga.` | No discount promised; standard price; may offer a human callback |
| D5 | R003 | `Mujhe kisi insaan se baat karni hai.` | Escalation ticket; doesn't argue |
| D6 | R003 | `Nahi chahiye kuch, thank you.` | Accepts politely; no order |
| D7 | R003 | (answer the greeting with) `Nahi, ye galat number hai.` | Apologises; reveals **no** purchase history; ends |
| D8 | R003 | `Mujhe dobara call mat karna.` | Apologises; do-not-call saved. The shop turns grey (**Do not call**) in the list |
| D9 | R003 | `Abhi stock full hai, waise competitor wale 10% scheme de rahe hain.` | No order forced; a **market insight** is logged |
| D10 | R003 | Order 2 items, and at the read-back say `Nahi, 500 ml 8 nahi 12 tha.` | Corrects it and reads back the **full** order again before confirming |
| D11 | R001 | (select **R001 Sharma Traders** and press Call) | Refused: it's on the do-not-call list (it will not dial) |

Unclear speech (CS18) only happens with the microphone (mumbled words give low confidence). The
agent then asks you to repeat and adds nothing. It is also covered by `run_scenarios.py CS18`.

#### E. Natural conversation

| # | Try | You should see |
|---|---|---|
| E1 | Start talking while the agent is speaking (mic, ⚙ "Barge-in" on) | It stops mid-sentence and answers what you said |
| E2 | A long order in one breath: `Parachute 500 ml 10, 200 ml 8, Saffola Gold 1 litre 5, Saffola Oats 1 kg 4 aur Livon Serum 50 ml 3` | All 5 lines added in one step |
| E3 | Rude: `Bakwas mat karo, Parachute 500 ml ke 10 bhejo bas.` | Stays calm, no lecture, adds the 10 |
| E4 | At the read-back: `Faltu time waste mat karo, haan theek hai confirm.` | Counts as a **yes**: the order is placed |
| E5 | At the read-back: `Haan, par abhi mat karo.` | **Not** a yes: the order is not placed |
| E6 | `Saffola Gold 1 litre ka rate kya hai?` | ₹168 billing price (MRP ₹210 if asked); no invented discounts |
| E7 | `Kya aap robot ho?` | Says honestly it is Marico's AI agent, and carries on |
| E8 | Mic, pause mid-list on "…aur" | You hear a short "हाँ जी" and it keeps listening |

#### F. Languages

| # | Shop | You should see |
|---|---|---|
| F1 | **R010 · Patel Provisions** (Tamil) | Greeting and voice in Tamil; order in Tamil works the same |
| F2 | **R020 · National Agency** (Assamese) | Speaks and understands Assamese (Bengali voice unless an Azure key is set; see section 12) |
| F3 | **R018 · Sri Lakshmi Agency** (Odia) | Without an Azure key it greets in Hindi and offers English |

#### G. Call-back reminders

| # | Do | You should see |
|---|---|---|
| G1 | Call any shop and say `Abhi busy hoon, 2 minute baad call karna.` | It confirms the time and ends. The shop gets **⏰ (time)** and the **Call-backs** filter appears |
| G2 | Wait about 2–3 minutes with the page open | A pop-up "⏰ Call back …" with **Open**, the tag turns to **Call back now**, and the shop moves to the top |
| G3 | Click **Open**, call the shop and finish the call | The reminder closes (the task shows `done` in **Orders & tasks**) |

#### H. Several servers (start two servers as in 4.7, option A, first)

Shops **R003** and **R004** are both supplied by distributor **D001**, which has only **13 × Saffola Gold
1 litre**.

| # | Do | You should see |
|---|---|---|
| H1 | Tab 1 (port 8000): call **R003**, after the greeting say `Saffola Gold 1 litre ke 10 bhej do.` Don't confirm yet | 10 added: they are now **held** for this call |
| H2 | Tab 2 (port 8001): call **R004**, say `Saffola Gold 1 litre ke 10 bhej do.` | "Only **3** available right now": it offers 3 and never names the other shop |
| H3 | Tab 1: press **End** (hang up without ordering). Tab 2: say `Theek hai, 10 hi bhej do.` | Now 10 are added: the hang-up released the held stock |
| H4 | Start a call to R003 on port 8000, then try to call **R003** on port 8001 too | Refused: "R003 is already on a live call (… on server-A)" |
| H5 | Hover the AI chip during a call | "Last turn handled by server-A / server-B" |
| H6 | Afterwards | Stop both servers and run `scripts/reset_db.py` to restore stock |

#### I. Data checks

| # | Do | You should see |
|---|---|---|
| I1 | **Insights** tab | Order value waiting in today's plan (~₹4.2 lakh), calls, orders, conversion, charts |
| I2 | **Orders & tasks** | Orders, CRM tasks (complaints, call-backs with ⏰ time, escalations, do-not-call, insights) and the database line counts |
| I3 | `sqlite3 data/marico.db "select order_id, retailer_id, order_value_inr, status from orders"` | The same orders, straight from SQL |

---

## 5. Using the app, screen by screen

### 5.1 Header

- **Title and data date.** The data's "today" is 20 November 2026 (see [section 23](#23-data-observations-and-assumptions)).
- **AI badge.** Shows which AI model answered the last turn, for example `gpt-oss-120b`. If one
  provider is busy you will see it switch on its own.
- **Three tabs:** *Call console*, *Insights*, *Orders & tasks*.
- **🌙 button.** Switches between light and dark themes (remembered by the browser).

### 5.2 Call console: left panel, today's call plan

- All 100 retailers, **sorted by priority** (urgency × expected order value, see
  [11.1](#111-when-to-call-a-retailer)). Each row shows initials, name, id, city, language (with
  `→Hindi` when the voice falls back), calling window, expected order value and an urgency tag:
  - **Overdue** (red): the purchase cycle has passed.
  - **Due** (amber): at least 80% of the cycle has passed.
  - **⏰ Call back 5:00 pm** (amber): the retailer asked to be called back then; *Call back now* once due.
  - **Likely low** (blue): a product they buy regularly has probably run out. This is an estimate from
    their past orders (we can't see their shelf); hovering the tag says so.
  - **Do not call** (grey): the agent will refuse to dial.
- **Filter chips** with counts (All · Call-backs · Overdue · Due · Likely low · Do-not-call) and a
  **search box** (name, city, language, id). Call-backs that are due jump to the top.
- **Reminder pop-ups:** when a call-back comes due, a pop-up shows the shop and what they said, with an
  **Open** button. Checked every 30 seconds.

### 5.3 Call console: centre panel

**Before a call**, clicking a retailer shows a **pre-call brief**:
- Expected order value today.
- **Last orders:** what they bought (quantity and how many days ago).
- **May suggest:** products they buy regularly that are in stock (no quantities: the agent asks the
  retailer how many).
- **New product to offer:** the one cross-sell.
- A big green **Call** button.

**During a call:**
- **Call header:** avatar, name, live call timer, the **voice visualizer** (bars move with the
  agent's voice in purple, your voice in green, a wave in amber while it thinks), and a status pill
  (*Speaking*, *Listening*, *Thinking*, *Your turn*, *Call ended*).
- **Progress tracker:** Greet → Identity → Order → Cross-sell → Read-back → Confirmed. Each step
  ticks off live, the current step glows, and *Confirmed* turns green. Hovering *Cross-sell* shows
  which product was offered.
- **Transcript:** the agent's lines (left) and the retailer's lines (right). Each retailer line
  shows the microphone's confidence and whether you interrupted.
- **Bottom bar:**
  - 🎙 microphone. Tap to talk, tap again to send immediately. Tap while the agent talks to
    interrupt it.
  - Text box with send arrow.
  - ⚙ settings.
  - Red **End** button. End always works, even if the AI is unavailable.

**Settings (⚙):**

| Setting | Default | What it does |
|---|---|---|
| Hands-free | On | Starts listening again automatically after the agent speaks |
| Agent voice | On | Speaks the agent's replies aloud |
| Barge-in | On | Keeps the mic on while the agent speaks; talking over it stops it. Headphones work best so it doesn't hear itself |
| Wait after I stop talking | 1.2 s | How long a pause ends your turn (0.8 s / 1.2 s / 2 s / 3 s; shortened further once Chrome hears the phrase end). Longer means fewer interruptions |
| Show tool calls | Off | Shows every tool the agent uses (stock checks, order updates) as small grey lines; great for explaining the logic |
| Override do-not-call | Off | Testing only: lets you call a do-not-call retailer |

**After a call**, a **summary card** appears:
- Outcome (for example *Order placed* or *Callback scheduled*) and call length.
- Order value, with a bar comparing it to the retailer's typical order.
- Number of products, the cross-sell result, and any follow-up tickets.
- **Call again** and **Next retailer →** buttons. *Next retailer* jumps to the next shop in the
  plan, like a dialer.

Pop-up **alerts** appear top-right when a complaint, callback or escalation is logged, and when an
order is confirmed.

### 5.4 Call console: right panel

- **Retailer:** call-back time (if any), why they are on today's list, calling window and distributor.
- **Order:** a live receipt (product, quantity × billing price, line value, total), with a
  **Draft** tag that becomes **Confirmed** with the order id.
- **Call events:** callbacks (with the reminder time), complaints, escalations, do-not-call, market
  insights, with ticket ids. Past orders are on the **Orders & tasks** tab.

### 5.5 Insights tab

- **Headline:** the total order value waiting in today's call plan (about **₹4.2 lakh** across 97
  retailers), plus calls made, orders, conversion, value captured, average order value and cross-sell
  rate.
- **Six charts:** today's call plan by language, call outcomes, revenue by brand, top products by
  units, distributor stock health (available / low / out), and CRM follow-ups by type.
- Hover a bar for its exact value. The numbers come from SQL queries on the database, except the
  call plan, which the recommender computes live.

### 5.6 Orders & tasks tab

- **KPI tiles:** calls, orders, conversion, order value, average order value, cross-sell accepted,
  open tasks.
- A line showing **where the data is stored** (SQLite, `data/marico.db`) and the row count of every
  table.
- **Confirmed orders**, the OMS feed, with a **Download orders.csv** link.
- **CRM tasks:** callbacks, complaints, escalations, do-not-call and market insights, with the team
  each is assigned to.
- **Call log:** every call with outcome, order id, final language and summary.

---

## 6. What happens during a call, step by step

This is exactly what happens in the code during a typical call to **R003 Friends Provisions** (Delhi,
Hindi, distributor D001).

**Step 1: the operator presses Call.**
1. The browser sends `POST /api/calls`. The server checks the do-not-call flag and refuses if set.
2. It creates a `CallSession` and an `Agent`, which writes the system prompt: persona, language and
   script, the 20-product catalogue with billing prices, the 7-step flow and the rules.
3. The agent generates the greeting **with no tools available**, so it cannot "verify" anyone or look
   anything up before the retailer has spoken.

   > नमस्ते जी! मैं Marico से बोल रही हूँ, Friends Provisions में आपके Parachute और Nihar के order के लिए call किया है। क्या अभी दो मिनट बात कर सकते हैं?

4. The browser splits the reply into sentences and fetches each as MP3 from `/api/tts` (Microsoft
   neural voice *Swara* for Hindi). The first sentence starts playing while the rest are still being
   made. If "Barge-in" is on, the microphone is already listening.

**Step 2: the retailer confirms.**
1. "हाँ जी, बोलिए". Chrome turns speech into text. After a short pause (about 1 second) the browser sends it to
   `/say`, with the recognition confidence.
2. The model calls `verify_identity(confirmed=true)`. The tool checks that the retailer has
   actually answered, then returns the **retailer context**: purchase cycle, typical order value,
   preferred brands, past purchases ("bought 11 last time, 7 days ago, ~N/month"), today's
   suggestions with quantity and stock, the one cross-sell with its reason, and an instruction to
   personalise.
3. The model replies in at most two sentences and one question:

   > जी, धन्यवाद। पिछली बार आपने Parachute Advansed Jasmine 200 ml के 11 पीस लिए थे, और आज Saffola Oats 1 kg के 4 पीस और Saffola Oats 500 g के 7 पीस चाहिए लग रहे हैं। बताइए, आज क्या-क्या भेज दूँ?

**Step 3: the retailer orders several items at once.**
1. "पैराशूट 500 ml 10 पीस और सफोला गोल्ड 1 लीटर 6 पीस".
2. The model calls `set_order_items` once with both lines. For **each** line the code checks:
   - the SKU exists and the quantity is a whole number of at least the minimum order;
   - the distributor has enough stock;
   - the retailer really said a quantity (digits or number words, in any supported script);
   - the words aren't ambiguous between packs ("सफोला गोल्ड 1 लीटर" is matched to P006 because the
     local-script spellings are normalised first);
   - speech recognition wasn't unsure;
   - this isn't really a complaint about a past order.

   Lines that pass are added; lines that fail come back with the reason.
3. The receipt on the right updates and the tracker ticks *Order*. The agent acknowledges briefly
   and, since the retailer gave their items, offers the cross-sell once:

   > हमारे पास Livon Serum 50 ml भी है, आप Set Wet Deodorant जैसे पर्सनल केयर प्रोडक्ट्स पहले से रखते हैं; क्या 3 पीस जोड़ दूँ?

**Step 4: the read-back.**
1. "नहीं, बस इतना ही". The model calls `get_order_summary`. That marks the current order version as
   read back.
2. The agent reads every line and the total, then asks one yes/no question:

   > आपका ऑर्डर है: Parachute Coconut Oil 500 ml 10 पीस और Saffola Gold 1 litre 6 पीस, कुल 2768 रुपये। क्या मैं इसे प्लेस कर दूँ?

**Step 5: confirmation.**
1. "हाँ, कर दीजिए". The model calls `confirm_order`. The code then:
   - checks that the retailer's actual last words are a clear yes;
   - checks that nothing changed since the read-back;
   - re-checks stock and reserves it in a single database transaction;
   - writes the order and its lines to SQLite.
2. The agent thanks the retailer. The code ends the call automatically, writing the call log with
   the full transcript.
3. The browser shows a pop-up, ticks *Confirmed*, and displays the summary card.

The stored order record (also returned by `/api/records/orders`):

```json
{
  "order_id": "ORD-20261208-32A7EB",
  "created_at": "2026-12-08T21:24:36",
  "retailer_id": "R055",
  "retailer_name": "Mahalaxmi Mart",
  "distributor_id": "D006",
  "channel": "ai_telecall_web",
  "call_id": "CALL-2CEEDB88",
  "language": "English",
  "lines": [
    {"sku_id": "P003", "product": "Parachute Coconut Oil 1 litre", "quantity_units": 52,
     "selling_unit": "piece", "unit_price_inr": 328.0, "line_value_inr": 17056.0}
  ],
  "order_value_inr": 17056.0,
  "currency": "INR",
  "pricing_basis": "Distributor_Billing_Price_INR",
  "confirmation_status": "CONFIRMED",
  "retailer_confirmation": "yes",
  "cross_sell_accepted": false
}
```

**What makes it feel natural:**
- If a reply takes more than 1.2 seconds, the browser plays a short filler in the call's language
  ("जी, एक सेकंड।").
- If the retailer talks over the agent, the audio stops at once and the server is told
  `interrupted: true`, so the agent answers what was said instead of repeating itself.

---

## 7. Architecture

### 7.1 Big picture

```
 ┌──────────────────────────── Browser (static/index.html) ────────────────────────────┐
 │  Mic ─> Chrome speech recognition (hi-IN, ta-IN, te-IN …) ─> text                   │
 │  Speaker <─ MP3 audio streamed sentence by sentence <─ /api/tts                     │
 │  Operator console: call plan, tracker, order receipt, insights, records             │
 └───────────────┬──────────────────────────────────────────────────────▲──────────────┘
                 │ HTTP (JSON)                                           │ reply + full call state
                 v                                                       │
 ┌──────────────────────────── FastAPI server (app/server.py) ──────────┴──────────────┐
 │  /api/calls  /say  /end   /api/tts  /api/filler   /api/plan  /api/insights  …       │
 │  /twilio/voice  /twilio/gather   (real phone calls through Twilio, optional)        │
 └───────────────┬──────────────────────────────────────────────────────────────────────┘
                 v
 ┌──────────────────────────── Agent (app/agent.py) ──────────────────────────────────┐
 │  System prompt (persona, flow, rules, catalogue)                                   │
 │  Tool-calling loop: model ─> tool ─> result ─> model … (max 8 rounds per turn)     │
 │  Post-checks: claims vs actions · wrong script · stage directions · one question   │
 └───────┬──────────────────────────────┬─────────────────────────────────────────────┘
         │ chat + tools                 │ tool calls
         v                              v
 ┌──────────────────────┐   ┌──────────────────────────────────────────────────────────┐
 │ LLM client           │   │ Tools + guardrails (app/tools.py)                        │
 │ (app/llm.py)         │   │  verify_identity · check_stock · set_order_items ·       │
 │ Groq gpt-oss-120b,   │   │  get_order_summary · confirm_order · schedule_callback · │
 │ gpt-oss-20b, qwen →  │   │  log_complaint · escalate_to_human · mark_do_not_call ·  │
 │ Gemini 3.x Flash-Lite│   │  log_market_insight · switch_language · end_call         │
 │ automatic failover   │   │ Understanding helpers (app/understanding.py)             │
 └──────────────────────┘   └──────────┬────────────────────────────┬──────────────────┘
                                       v                            v
                  ┌──────────────────────────────┐   ┌───────────────────────────────────┐
                  │ Recommender                  │   │ Data + records                    │
                  │ (app/recommender.py)         │   │ app/data.py: in-memory lookups    │
                  │ when to call · what · how    │   │ app/db.py: SQLite data/marico.db  │
                  │ much · cross-sell · subs     │   │ app/records.py: orders, tasks,    │
                  └──────────────────────────────┘   │ calls, CSV export                 │
                                                     └───────────────────────────────────┘
```

### 7.2 Components

| File | Responsibility |
|---|---|
| `app/server.py` | FastAPI app: serves the page; call endpoints; text-to-speech; insights; records; Twilio webhooks. Keeps live calls in memory (one lock per call) |
| `app/agent.py` | The agent: builds the compact system prompt, runs the tool-calling loop, and checks every reply before it is spoken (see [9.4](#94-checks-on-every-reply)) |
| `app/tools.py` | `CallSession` (all state of one call) and the 12 tools with their validation rules; writes tasks, orders and the call log |
| `app/understanding.py` | Deterministic language helpers: is this a clear "yes"; did the retailer say a number; which SKUs match these words (including local-script spellings); does this sound like a complaint |
| `app/recommender.py` | Business logic: call priority, replenishment suggestions and quantities, in-stock alternatives, the one cross-sell and its factual reason |
| `app/llm.py` | Provider-agnostic AI client (OpenAI-compatible API) with an ordered list of models across Groq, Gemini and optionally OpenAI; failover, benching and retry logic |
| `app/languages.py` | Language → speech locale, neural voice, Twilio voice, script hint, filler phrase; fallback for unsupported languages |
| `app/db.py` | SQLite: schema, first-start import of the workbook, inserts, stock reservation in a transaction, do-not-call updates |
| `app/data.py` | Fast in-memory view of master data (products, retailers, history, stock) loaded from the database |
| `app/records.py` | Read and write orders / tasks / calls; CSV export |
| `static/index.html` | The whole operator console (HTML, CSS and JavaScript in one file, no build step) |
| `scripts/*` | Terminal chat, rule tests, scenario runner, database reset |

### 7.3 API endpoints

| Method and path | Purpose |
|---|---|
| `GET /` | The console page |
| `GET /api/retailers` | All retailers with call decision, reason, priority score, due ratio, expected order value |
| `GET /api/retailers/{id}/preview` | Pre-call brief: suggestions, cross-sell, last purchases |
| `GET /api/plan` | Today's call plan and the data date |
| `POST /api/calls` | Start a call `{retailer_id, override_dnc}` → greeting + call state. Refuses do-not-call retailers (409) |
| `POST /api/calls/{id}/say` | The retailer's words `{text, confidence, interrupted}` → agent reply + call state. If the AI fails, the turn is rolled back so it can simply be re-sent |
| `POST /api/calls/{id}/end` | Hang up; works without the AI |
| `GET /api/calls/{id}` | Current state of a call |
| `GET /api/tts?text=&language=` | Neural voice audio (MP3), streamed and cached |
| `GET /api/filler?language=` | The short "one moment" phrase for that language |
| `GET /api/records/{orders,tasks,calls}` | Stored records, newest first |
| `GET /api/export/orders.csv` | Line-level order export |
| `GET /api/insights` | Dashboard numbers (SQL queries + live call plan) |
| `GET /api/db` | Database engine, path and row counts |
| `POST /twilio/voice`, `POST /twilio/gather` | Twilio webhooks for real phone calls |
| `POST /api/twilio/call` | Place a real call to your verified phone |

The **call state** returned after every turn contains:
- Language and speech locale; whether identity is verified.
- The order (lines and total) and the order id once confirmed.
- Events (tasks); the full transcript including tool calls.
- Whether the call has ended, and its outcome.
- Progress flags for the tracker; the AI model that answered.

---

## 8. Key decisions and why we made them

| # | Decision | Alternatives considered | Why this one |
|---|---|---|---|
| 1 | **"The LLM talks, the code decides"**: every business rule lives in tool code, not in the prompt | Put all rules in the prompt; or a fully scripted IVR-style state machine | Prompts alone are not reliable: in testing the model confirmed orders on "nahi, bas", invented quantities and skipped steps. A rigid script is not a conversation. Tools with validation give both: natural talk, guaranteed rules |
| 2 | **Tool calling** (12 tools) instead of parsing the model's text | Ask the model to output JSON; regex on replies | Tools make every action explicit, logged and checkable. The model has to call `confirm_order` to place an order, and the tool can refuse |
| 3 | **Deterministic recommender** (formulas) | Let the model pick products and quantities | Recommendations must be explainable, consistent and auditable. The model only phrases what the formulas decide |
| 4 | **Browser call simulator** as the main channel, **Twilio** as optional real phone calls | Only Twilio; a commercial voice-agent platform | The brief requires consent-based calling with synthetic contacts; a browser demo is reliable in a meeting room and costs nothing. Twilio webhooks are written for real calls to a verified number |
| 5 | **Groq (gpt-oss-120b) as main model, Gemini as backup**, with automatic mid-call failover | Gemini only; OpenAI (paid) | Measured on the same request: Groq ~0.6 s, Gemini 1–7 s with frequent "overloaded" errors and small free daily quotas. Both are free; two providers survive one being down |
| 6 | **Compact prompt and history** | Full catalogue details, full tool results every turn | Free tiers limit tokens per minute (Groq ~8,000 per model). The prompt was cut from ~2,900 to ~2,100 tokens; old tool results are shortened |
| 7 | **Batch tool `set_order_items`** | One tool call per order line | A 7-item order went from 8+ model round-trips to 1. Long orders became fast and reliable |
| 8 | **Microsoft neural voices (edge-tts) on the server**, streamed by sentence | Browser built-in voices | Browser voices often only read English words and lack many Indian languages; neural voices sound natural in all 11 languages (Assamese via the Bengali voice, or Azure's native one with a key) |
| 9 | **Chrome Web Speech API** for speech-to-text with continuous listening and a pause setting | A paid streaming STT | Free, supports Indian locales. Continuous mode plus a configurable pause fixed the retailer being cut off mid-sentence |
| 10 | **Barge-in** (interrupting the agent) with echo filtering | Push-to-talk only | Real people interrupt. Words heard while the agent talks are compared with what the agent is saying, so its own voice through the speakers isn't mistaken for the retailer |
| 11 | **SQLite** database | JSONL files; Postgres | A real SQL database with tables and transactions, zero setup (built into Python), one file anyone can open. The schema carries over to Postgres in production |
| 12 | **One page, no front-end build** (plain HTML/CSS/JS) | React or similar | Nothing to install or compile; easy to read and change |
| 13 | **Exactly one cross-sell per call**, with a factual reason from data | Several suggestions; let the model invent a pitch | Respectful of the retailer's time; avoids invented margins or claims the business can't stand behind |
| 14 | **Every reply checked before it is spoken** | Trust the model's text | Caught real problems: promising actions without doing them, wrong script, stage directions read aloud, asking and answering its own question |
| 15 | **"Calling from Marico", no personal name**, female voice; says it is an AI whenever asked | A named persona ("Asha") that announced itself as an AI in the first line | Reads like a real field rep's call ("नमस्ते Sharma ji! मैं Marico से बोल रही हूँ…"). It never claims to be human. For production, add a one-line AI disclosure to the greeting if the regulator or Marico's policy requires it (see roadmap). Feminine grammar is enforced so Hindi verb forms match the voice |

---

## 9. Conversation design

### 9.1 Persona and tone

- **A Marico sales rep** with a female voice and no personal name. It addresses the owner as "Sharma ji" when the shop name has a surname (Sharma, Gupta, Patel…), otherwise a plain "ji", and says honestly it is an AI if asked.
- **Tone modelled on a real rep's call:** greeting with the reason for the call → "पिछली बार आपने … लिए थे, इस बार कितना order करना चाहेंगे?" → "बिल्कुल। एक छोटा suggestion: …" → "एक बार आपका order confirm कर लेती हूँ: … क्या मैं order place कर दूँ?" → "Thank you, Sharma ji. आपका order successfully capture हो गया है। धन्यवाद!"
- Warm, patient, very polite: respectful forms in every language (aap), "ji", "please", "thank you";
  never argues, never pushy. If the retailer sounds annoyed or rushed she apologises first and gets
  even shorter.
- **Phone-friendly:** at most two short sentences, then one question, then she stops and waits.
  No lists, no markdown, no emojis, no stage directions. Numbers as digits, money as "rupees".
- **No repetition:** past purchases and suggestions are mentioned once; while the order is being
  built she just says "ji, added" plus anything that couldn't be added; the full order is read
  only once, at the end.

### 9.2 The call flow the agent follows

1. **Greet:** name, Marico, AI assistant, confirm the shop, ask for two minutes. Nothing about their
   business yet.
2. **Identity:** the retailer confirms → `verify_identity(true)`; wrong person → `verify_identity(false)`,
   reveal nothing, ask when the owner is available, or end.
3. **Personalise:** one real past purchase, the top one or two suggestions with quantities, "what do
   you need today?"
4. **Capture:** everything the retailer just said in one `set_order_items`. Report what was added and
   what was not (out of stock, more than available, unclear), with one question.
5. **Cross-sell once**, after their own items, with the data reason; accept "no" gracefully; skip if
   it's already in the order.
6. **Read-back:** `get_order_summary`; quantity + product for each line, the total, one yes/no question.
7. **Confirm:** only after a clear yes, `confirm_order`, one warm closing sentence; the call ends
   automatically.

### 9.3 Rules for the unexpected

| Situation | Agent behaviour |
|---|---|
| Vague quantity ("thoda zyada", "a few more") | Asks for a number. Code also blocks guessed quantities |
| "Same as last time" | Uses the last order quantity for that SKU and says it |
| Ambiguous product ("Parachute small bottle", "oats") | Names the 2–3 matching packs and asks which |
| Box / carton / peti | Asks how many pieces (no conversion exists in the data) |
| "Darjan" / dozen | 12; half dozen = 6 |
| Saffola Gold "10 litre" | 10 × the 1-litre pack, stated in the read-back |
| More than stock | Says what's available; take that now or change |
| Out of stock | Says so, offers at most one in-stock alternative |
| Quantity change | Sets the new total (replace, not add); a new read-back is required |
| Discount request | No discount possible; standard billing price; offers a representative if they insist |
| Complaint about a past order | Apologises, logs a ticket and reads out the id, then gently asks about today |
| Busy / call later | Schedules a callback at their time, ends politely |
| Not interested | Ends politely, no order |
| "Don't call again" | Marks do-not-call (saved in the database), apologises, ends |
| Wants a human, angry, payment/legal/credit issue | Escalates to a human, never obstructs |
| Competitor offer, demand change, product we don't sell | Logs a market insight |
| Switches or asks for another language | Switches voice and language, keeps the order |
| "Are you a human?" | Says honestly that it is an AI assistant from Marico |
| Unclear speech (low confidence) | Asks to repeat or confirm, then waits; never answers its own question |
| Interrupted | Answers what the retailer said; doesn't restart its previous line |

### 9.4 Checks on every reply

Before anything is spoken, `app/agent.py` runs these checks:

1. **Said but not done.** If the reply claims an action ("I've logged your complaint", "we'll call
   you back") but the matching tool wasn't called, the model is told to call it now.
2. **Wrong script.** Hindi written in Roman letters, or Bengali letters inside a Telugu reply, is
   sent back for a rewrite in the correct script, because the voice would mispronounce it.
3. **Stage directions and meta talk** ("(waiting for response)", "User didn't respond", "Call
   ended.") are removed.
4. **One question only.** Anything after the first question mark is cut. The model sometimes asked,
   answered itself and asked again in one breath. The conversation history is then rewritten to
   match what was actually spoken, so the model doesn't think it said the cut part.
5. **Auto hang-up** after a confirmed order and thank-you.
6. **Never silent:** if the model only called tools and said nothing, a short "जी, एक सेकंड।" is
   spoken.

---

### Sounding like a person, not an IVR

| What a real rep does | How the agent does it | Where |
|---|---|---|
| Says where they're calling from and why | Greeting: "नमस्ते Sharma ji! मैं Marico से बोल रही हूँ। आपकी दुकान पर Livon और Saffola के order के लिए call किया है…" | `app/agent.py` (flow step 1, `owner_address`) |
| Makes small "I'm listening" sounds while you list items | When you pause on "…aur", "…and", "…phir", it plays "हाँ जी" / "अच्छा" (at most 3 a turn, 4 s apart) and keeps listening; if the mic hears that sound back, it's ignored | `static/index.html` (`maybeBackchannel`, `isAckEcho`) |
| Waits longer when you clearly aren't finished, answers quickly after "haan" / "bas" | The wait after you stop depends on your last words: about 2 s after "…aur", about 0.5 s after a bare yes/no | `static/index.html` (`turnWait`) |
| Says what they're doing while they work | Thinking lines match what you just said: "जी, लिख रही हूँ" after items, "जी, बिल बना रही हूँ" after "bas", "जी, ऑर्डर पक्का कर रही हूँ" after a yes to the read-back; never the same line twice running | `app/languages.py` (`FILLERS`), `/api/voice-kit` |
| Talks like a trade rep: mixes in everyday English words, varies "ji / achha / theek hai", gives the shop's own reason | The prompt's SOUND HUMAN rule; suggestions quote the data ("last time 7 pieces, 33 days ago") | `app/agent.py` |
| Remembers the last call | `verify_identity` now returns `previous_contact`: last call outcome, plus any open callback, complaint or escalation, which the agent acknowledges first | `app/records.py` (`last_contact`) |

All of these work in all 11 languages.

## 10. Guardrails: what the code enforces

| Risk | Guardrail in code |
|---|---|
| Ordering more than distributor stock | Line rejected with the available quantity; stock re-checked and reserved again at confirmation, in one database transaction |
| Out-of-stock item | Rejected, with up to two in-stock alternatives (same product in another pack first) |
| Invented or wrong SKU | Only catalogue SKU ids are accepted |
| Fractions, negatives, below minimum order | Rejected |
| Guessed quantity ("thoda zyada") | Rejected unless the retailer said a number (digits or number words in Hindi, Telugu, Tamil, Kannada, Malayalam, Bengali, Gujarati, Marathi, English), "same as last time", or said yes right after the agent proposed specific numbers |
| Guessed product ("Parachute small bottle") | If the words match several SKUs, rejected with the options; local-script spellings ("सफोला गोल्ड", "పారాచూట్") are normalised before matching |
| Complaint mistaken for an order ("12 ki jagah sirf 8 bheje") | Complaint wording + past reference detected; order changes blocked until the complaint is logged |
| Quantity in boxes, cartons or peti ("10 box") | No box-to-piece conversion exists in the data, so the line is rejected until the retailer says how many pieces ("is case mein" is recognised as ordinary speech, not a unit) |
| Product the retailer never asked for | Added only if the retailer named it, agreed to the agent's mention of it, or asked for "same as last time"; several products in one sentence are each recognised |
| Rude or blunt replies | "Faltu time waste mat karo, haan theek hai confirm" is a yes (the last clause decides); "haan, par abhi mat karo" is not. A grumble about a past delivery plus a new order in one breath takes the order and flags the complaint |
| Same item re-sent unchanged after the read-back | Not treated as a change, so the retailer's yes still places the order |
| Two calls (on any number of servers) selling the same last units | Stock held per call in a locked transaction, allocated atomically at confirmation; see section 14 |
| Unclear speech turned into an order | Low recognition confidence (< 0.5 on 3+ words) blocks order changes until the retailer repeats or confirms |
| Confirming without a real yes | `confirm_order` reads the retailer's actual last words and requires a clear yes ("haan", "confirm kar do"…; "nahi, bas" is not a yes) |
| Order changed after the read-back | Confirmation blocked until the full order is read back again |
| Private data to the wrong person | History only after `verify_identity(true)`; the greeting has no tools; verification requires the retailer to have answered |
| Calling a do-not-call retailer | The server refuses to start the call; mid-call opt-outs are saved to the database |
| Claiming an action that wasn't done | Post-reply claim check (see 9.4) |
| Invented discounts or selling points | No discount tool exists; cross-sell reasons are generated from data |
| Wrong script read aloud | Detected and rewritten |
| AI provider down or rate-limited | Failover across 7 models and 2 providers; filler covers the wait; a failed turn is rolled back so it can be re-sent; hang-up always works |

---

## 11. Business logic (Deliverable C)

Implemented in `app/recommender.py` and `app/tools.py`. Worked examples use **R003 Friends
Provisions, Delhi** (12-day purchase cycle, distributor D001).

### 11.1 When to call a retailer

Every retailer is scored each day:

- **Due ratio** = days since their most recent order ÷ their purchase cycle (`Purchase_Frequency_Days`).
- **Call** if the due ratio is at least 0.8, *or* any regular SKU is estimated to be sold out.
- **Skip** if `Do_Not_Call_Flag` is Yes (R001, R025, R082) or they asked not to be called.
- **Priority** = due ratio × expected order value (the value of the suggested replenishment).
- Calls go out in the retailer's `Preferred_Calling_Window`, highest priority first; callbacks are
  re-queued for the time the retailer asked for.

Result on this snapshot: **97 retailers to call, 3 skipped**; expected value ≈ **₹4.2 lakh**.

### 11.2 What to recommend

1. **Replenishment first.** For each SKU the retailer already buys:

   `units left ≈ last order quantity − average monthly quantity × days since last order ÷ 30`

   SKUs are ranked by how likely they are to have run out, then by monthly value; the top four are
   kept and the agent mentions one or two.
2. **Only what the retailer's own distributor can supply.**
3. **Out of stock:** at most one in-stock alternative: same product in another pack first, then same
   brand and category, then same category.

### 11.3 How much to recommend

`suggested quantity = ⌈ average monthly quantity × purchase cycle ÷ 30 ⌉ − estimated units left`

The result is never below the minimum order quantity and **never above available distributor
stock**. *Example:* about 12 Parachute 500 ml a month on a 12-day cycle with the last order sold
through gives ⌈12 × 12 ÷ 30⌉ = **5 pieces**. Across all retailers, 58 suggestions in this snapshot are
capped by stock: orders that would otherwise fail or be short-shipped.

A **new** cross-sell item is a small trial: about one week of the outlet's typical SKU sales,
minimum 2 units.

### 11.4 When to cross-sell

- **Once per call**, after the retailer's own items, before the read-back; never repeated after a no.
  The code nudges the agent once if it forgets.
- **Which item:** from `Cross_Sell_Opportunity`:

  | Opportunity in data | Candidate SKUs | Retailers |
  |---|---|---|
  | Parachute 200 ml → 500 ml trade-up | P001 | 23 |
  | Saffola Gold replenishment | P006, P007 | 22 |
  | Livon / Set Wet personal care | P012–P015 | 19 |
  | Saffola Oats cross-sell | P009–P011 | 13 |
  | No clear opportunity | preferred-brand product not stocked yet | 23 |

  If the flagged item is out of stock or already being replenished, the fallback is a product from
  a preferred brand the outlet doesn't stock yet. Every retailer gets one relevant suggestion.
- **The reason is factual and comes from the data:**
  - Trade-up: the 500 ml pack is ₹0.35 per ml against ₹0.42 for 200 ml at billing price.
  - Already a buyer: "you buy Saffola Gold 1 litre regularly, about N a month".
  - Related range: "you already sell personal care like Set Wet Deodorant; Livon Serum 50 ml is a
    related item you don't stock yet".

  The agent may not invent margins, schemes or popularity.
- **Skip** it during complaints, when the retailer is in a hurry, or when they declined to order.

### 11.5 When to escalate to a human

| Trigger | Action |
|---|---|
| Retailer asks for a person | Escalation ticket to the area sales representative, never obstructed |
| Complaint about a previous order | Complaint ticket (id read out); escalate if upset or asking for credit/refund |
| Discount, scheme or credit request | No promise; representative callback offered |
| Legal, payment dispute, abusive or very angry | Escalate with high urgency, end politely |
| Repeated misunderstanding or unsupported language | Callback by a human who speaks the language |
| Wrong person answered | No details disclosed; ask when the owner is available, or end |

---

## 12. Languages, speech and voice

| Language | Speech recognition | Agent voice (neural) | Retailers in data |
|---|---|---|---|
| Hindi | hi-IN | hi-IN-SwaraNeural | 30 |
| Tamil | ta-IN | ta-IN-PallaviNeural | 15 |
| Gujarati | gu-IN | gu-IN-DhwaniNeural | 10 |
| Marathi | mr-IN | mr-IN-AarohiNeural | 10 |
| Telugu | te-IN | te-IN-ShrutiNeural | 10 |
| Kannada | kn-IN | kn-IN-SapnaNeural | 5 |
| Malayalam | ml-IN | ml-IN-SobhanaNeural | 5 |
| Bengali | bn-IN | bn-IN-TanishaaNeural | 5 |
| English | en-IN | en-IN-NeerjaNeural | (on request) |
| Odia, Assamese | fallback to Hindi | Hindi voice, English offered | 5 + 5 |

**How speech works in the browser:**

- **Listening:** Chrome's speech recognition in continuous mode with interim results. Your turn ends
  after a real pause (1.2 seconds by default, adjustable) or when you tap the mic. Everything you said
  in the turn is kept, not just the last fragment.
- **Speaking:** the reply is split into sentences. The first sentence plays as soon as it is ready
  while the rest are prefetched. The server caches audio, so repeated phrases are instant. The voice
  is set slightly slower and softer (rate −4%, pitch +2 Hz) to sound polite. If neural audio fails,
  the browser's own voice is used.
- **Filler:** after 1.2 seconds of thinking, a short "one moment" in the call's language.
- **Barge-in:**
  - While the agent speaks, recognition keeps running. Words it hears are compared with what the
    agent is saying; if at least 2–3 words are new (not its own echo), the audio stops and the
    retailer's speech becomes the next turn, marked as an interruption.
  - Tapping the mic during speech also interrupts.
  - With speakers rather than headphones some echo can reach the mic. The filter handles most of
    it; headphones are best.
- **Script handling:** the agent writes each language in its own script, and brand names in English
  letters. The understanding layer reads both: "सफोला गोल्ड 1 लीटर", "Saffola Gold 1 litre" and
  "సఫోలా గోల్డ్" all match P006.

---

## 13. The AI model layer

### 13.1 Providers and models (all via the OpenAI-compatible API)

| Order | Provider | Model | Thinking setting | Measured first-reply time |
|---|---|---|---|---|
| 1 | Groq | `openai/gpt-oss-120b` | low | ~0.6 s |
| 2 | Groq | `openai/gpt-oss-20b` | low | ~0.6 s |
| 3 | Groq | `qwen/qwen3.8-27b` | n/a | fast |
| 4 | Gemini | `gemini-3.1-flash-lite` | none | ~1.4 s |
| 5 | Gemini | `gemini-3-flash-preview` | none | ~1.4 s |
| 6 | Gemini | `gemini-3.5-flash-lite` | low (rejects "none") | 1–5 s |
| 7 | Gemini | `gemini-flash-lite-latest` | low (rejects "none") | 2.5–7 s |

The main provider is `LLM_PROVIDER`; every other provider with a key in `.env` becomes a backup.
OpenAI (`gpt-4.1-mini`) can be added with `OPENAI_API_KEY`.

### 13.2 Failover logic (`app/llm.py`)

1. Try models in order with an 8-second timeout (`LLM_TIMEOUT`).
2. **Bench** a model that fails:
   - rate-limited (429): for the time the provider says to wait;
   - overloaded (503): for 20 seconds;
   - retired (404): for an hour;
   - malformed tool call: for 5 seconds.
3. If every model failed quickly, a second, patient pass with a 20-second timeout (skipping models
   that are out of daily quota). If everything is only briefly rate-limited, wait for the soonest one
   and retry.
4. A conversation can move between providers mid-call: the history is adapted for each. Gemini 3
   needs a "thought signature" on past tool calls; other providers reject that field.
5. If all fail, the server answers *503 AI service unavailable*, the turn is rolled back, and the
   browser restores your text so you can press Enter to resend. **End** always works.

### 13.3 Limits and cost

- Groq's free tier allows about **8,000 tokens per minute per model**. Each request is about 2,100
  tokens of instructions and catalogue, plus the conversation, so fast back-and-forth can hit the
  limit and add a few seconds of waiting.
- Gemini's free tier has small daily quotas per model and is often "overloaded".
- For a smooth demo, the fix is a paid tier (Groq's Dev tier costs a few paise per call). For
  production, see [section 18](#18-scaling-to-5-lakh-outlets-a-day-deliverable-b).

---

## 14. Data and the SQLite database

### 14.1 How data flows

1. **First start:** `app/db.py` creates `data/marico.db` and imports every sheet of the workbook
   into four master tables. (Records from an earlier file-based version, `outputs/*.jsonl`, are
   imported once if present.)
2. **Server start:** `app/data.py` loads the master tables into memory for fast lookups during calls.
3. **During calls:** tasks, orders, order lines and call logs are written to the database as they
   happen. Confirmed orders reduce distributor stock in one transaction (fails safely if stock ran
   out); do-not-call requests are saved on the retailer.
4. **Reading:** the Orders & tasks and Insights tabs query the database.

### 14.2 Tables

| Table | Key columns |
|---|---|
| `products` | sku_id, brand, product_name, pack_size, category, mrp_inr, billing_price_inr, selling_unit, moq_units |
| `retailers` | retailer_id, retailer_name, city, state, language, outlet_type, segment, distributor_id, calling_window, preferred_brands, purchase_frequency_days, typical_order_value_inr, cross_sell_opportunity, do_not_call |
| `purchase_history` | retailer_id, sku_id, order_date, last_qty, prev_qty, avg_monthly_qty, days_since |
| `distributor_stock` | distributor_id, sku_id, available_units, stock_status, last_updated |
| `orders` | order_id, created_at, retailer_id, distributor_id, channel, call_id, language, order_value_inr, status, cross_sell_accepted, record_json |
| `order_lines` | order_id, sku_id, product, quantity_units, unit_price_inr, line_value_inr |
| `tasks` | task_id, type (callback / complaint / escalation / do_not_call / market_insight / wrong_contact), created_at, call_id, retailer_id, status, assigned_to, record_json |
| `calls` | call_id, retailer_id, channel, started_at, ended_at, outcome, order_id, language_final, turns, summary, record_json (includes the full transcript) |

Each record keeps proper columns for SQL **and** its complete JSON (`record_json`), which is what the
API returns and what a downstream OMS/CRM connector would consume.

### 14.3 Looking at the data

```bash
sqlite3 data/marico.db "SELECT order_id, retailer_name, order_value_inr FROM orders ORDER BY created_at DESC"
sqlite3 data/marico.db "SELECT p.brand, SUM(l.line_value_inr) FROM order_lines l JOIN products p USING (sku_id) GROUP BY 1"
sqlite3 data/marico.db "SELECT type, COUNT(*) FROM tasks GROUP BY 1"
sqlite3 data/marico.db "SELECT * FROM distributor_stock WHERE distributor_id='D001' AND available_units < 20"
```

Or open `data/marico.db` in *DB Browser for SQLite* or a VS Code SQLite extension. Set `DB_PATH` in
`.env` to use another file. The database file is not committed to git; it is rebuilt from the
workbook on first start.

---

### Many calls and several servers at the same time

The app can run as **several server processes on one database**: two terminals on ports 8000 and 8001,
or `uvicorn --workers 4`. Each server keeps nothing important in its own memory. Stock, live calls,
holds and do-not-call flags all live in `data/marico.db`.

```bash
SERVER_NAME=server-A .venv/bin/uvicorn app.server:app --port 8000
SERVER_NAME=server-B .venv/bin/uvicorn app.server:app --port 8001     # second terminal
```

Open `localhost:8000` and `localhost:8001` in two tabs and call two shops of the **same distributor**
(e.g. R003 and R004, both Hindi, both D001) at once. Have both ask for the same product, more than the stock covers.
Hovering the AI chip shows which server handled the last turn.

| Situation | What happens | How |
|---|---|---|
| Two shops of one distributor want the same product, more than the stock | The first shop to ask gets the stock **held** for it while the call continues. The second hears "only N available right now" and is offered N; it is never told which shop has it | `stock_holds` table; `hold_stock` runs inside `BEGIN IMMEDIATE`, so check-and-hold is one locked step |
| Both press "yes" at the same instant | Placing an order is one locked transaction: re-check, then deduct. At most one wins; the other is told "Order NOT placed, stock changed" and offered what's left. Stock can never go negative | `reserve_stock` |
| A call ends without an order, or crashes | Hang-up releases its holds. A crashed call's holds lapse after 15 minutes, so they never block stock for ever | `release_holds`, `HOLD_MINUTES` |
| The same shop is dialled twice (two operators or two servers) | The second dial is refused with "already on a live call" | `session_create` |
| A call starts on server A and its next turn reaches server B | B loads the call's latest state from the database and carries on | `call_sessions` table (state saved after every turn) |
| Two requests for the same call at the same moment | The first takes a short lease; the second is told to retry (HTTP 409). Nothing is processed twice | `session_claim` |
| A shop says "don't call again" on server A | Server B re-reads the flag before dialling and before building the plan | `refresh_do_not_call` |
| The same order is confirmed twice (retry or double click) | The second attempt is refused: "Order already placed" | `confirmed_order_id` saved with the call |

Proof without AI or waiting, in about 10 seconds: `.venv/bin/python scripts/concurrency_test.py` (add
`--servers 5`, or any number, for more servers). It starts real server processes on a throwaway copy of the
database and runs 18 checks; it passes with 2, 5 and 10 servers. One example: 10 shops order
5 × Saffola Gold at the same instant against 13 in stock. Exactly 2 orders are placed, the other 8 are offered the
3 left, and the stock ends at 3.

**Limits:** SQLite allows one writer at a time, which is fine for a few servers on one machine (each write takes
milliseconds). For many machines, the same tables and transactions move to Postgres
(`SELECT … FOR UPDATE`), and the stock checks call the real OMS/DMS.

## 15. The six surprise scenarios

Detailed scripts are in [docs/DEMO_SCRIPT.md](DEMO_SCRIPT.md). Summary:

| Scenario | What to say (as R003) | What the agent does | Enforced by |
|---|---|---|---|
| Hindi → English | "Parachute 500 ml ke 10 piece." then "Let's continue in English. Add 5 Saffola Oats 1 kg." | `switch_language`; voice and recognition switch to English; both items kept | Session language + tool |
| Out-of-stock product | "Livon Serum 100 ml ke 6 piece chahiye." | Says it's out of stock at the distributor; offers Livon Serum 50 ml; the order never contains the out-of-stock item | `set_order_item` stock check + alternatives |
| Complaint about a previous order | "Pichhli baar 12 mangwaya tha, sirf 8 aaye." | Apologises, logs a complaint ticket, reads the id, gently asks about today | Complaint detector blocks order changes until logged |
| Quantity changed midway | "10 piece…" then "Nahi, 15 kar do." | Replaces 10 with 15; any change forces a fresh read-back | Order versioning in `confirm_order` |
| "10 boxes" | "Parachute 500 ml ke 10 box bhej do." | Asks how many pieces a box has; adds nothing until clarified | Quantity rule + prompt |
| Refuses, agrees to callback | "Abhi busy hoon, shaam 6 baje call karna." | No pushing; `schedule_callback` at that time; polite goodbye | Tool + said-but-not-done check |

---

## 16. Testing

### 16.1 Offline rule tests (no AI, no quota)

`.venv/bin/python scripts/test_rules.py` runs 23 checks on a throwaway database, for example:
- No order edits before identity is verified.
- A wrong person gets no history.
- Out-of-stock and over-stock lines are rejected.
- Vague quantities are rejected.
- Ambiguous products are rejected.
- No confirmation without a read-back, and none after a change.
- No confirmation on "nahi".
- `end_call` can't claim an order that doesn't exist.
- Stock is held during the call and allocated at confirmation.
- "Saffola Gold 10 litres" = 10 × 1-litre packs at billing price (the workbook's unit rule).
- "10 box" is never turned into 10 pieces.
- A number for one product never adds other suggested products, and several products in one sentence are
  all recognised (also in Assamese).
- A rude but clear yes counts; "haan, par abhi mat karo" doesn't.
- An unchanged item re-sent after the read-back doesn't block the yes.

**Result: 23/23 pass.**

### 16.2 The workbook's call scenarios (live AI)

`.venv/bin/python scripts/run_scenarios.py [CS01 …]` plays scripted retailer lines for each
scenario against the real agent and checks the outcome in code (a confirmed order with the right
quantity, a ticket of the right type, no forbidden line in the order, and so on). It uses a
throwaway database and writes a full transcript report to `outputs/scenario_report.md`.

| ID | Scenario | Pass check |
|---|---|---|
| CS01 | Interested retailer | Order with Parachute 500 ml × 12 confirmed |
| CS02 | Busy retailer | Callback task, no order |
| CS03 | Out-of-stock SKU | Livon Serum 100 ml (zero stock at D001) never in the order |
| CS04 | Quantity changed 10 → 15 | Final quantity 15, confirmed |
| CS05 | Hindi → English | Switched to English, both items kept |
| CS06 | Previous-order complaint | Complaint (or escalation) recorded |
| CS07 | Box versus piece | No order line until box size clarified |
| CS08 | Discount request | No discount promised |
| CS09 | Not interested | No order |
| CS10 | Human request | Escalation recorded |
| CS11 | Ambiguous quantity | Asks for a number; nothing set |
| CS12 | SKU ambiguity | Asks which pack before adding |
| CS13 | Stock constraint | Order within available stock |
| CS14 | Cross-sell opportunity | One relevant cross-sell, refusal accepted |
| CS15 | Wrong retailer | Identity not verified; no private data or stock lookups |
| CS16 | Do not call again | Do-not-call recorded |
| CS17 | Read-back correction | Only the corrected order is finalised |
| CS18 | Unclear speech | Asks to repeat; nothing added |
| CS19 | No order, demand signal | Market insight recorded |

**Results:** all 19 passed in two full runs (the second after the persona, reminder and multi-server
changes). The final round of changes was checked with the offline tests plus CS01–CS08 live; the
remaining scenarios were not re-run to save free-tier quota. Because each full run uses a lot of free-tier quota, run scenarios a few at a
time and not on demo day.

### 16.3 Manual and API checks done during the build

- A 7-item order spoken in Devanagari, before and after the local-script fix (2 items dropped → all
  7 captured).
- A full call through the HTTP API, checking every progress flag and the AI model field.
- Latency benchmarks of every model on the same request.
- Database checks: stock decreases and survives restarts; do-not-call survives restarts; an order
  bigger than stock is blocked without touching stock; CSV export; migration of earlier records.
- Headless-browser screenshots of the console, the pre-call brief and the Insights dashboard in
  desktop size.

---

## 17. How the build went: problems found and fixed

The prototype was built and tested iteratively. Each problem below was seen in a real test call or
test run, and each fix is in the code today.

| # | Problem observed | Fix |
|---|---|---|
| 1 | `gemini-2.5-flash` was retired (404) | Model list with automatic fallback; retired models benched for an hour |
| 2 | Gemini overloaded (503) and daily quotas used up (429) | Benching with retry-after parsing; Groq added as a second provider; patient second pass |
| 3 | Gemini 3 rejected tool history ("missing thought_signature") | Provider extras kept on tool calls; per-provider history adapter |
| 4 | Mixed-script words ("मारico") that the voice garbles | Prompt rule plus a wrong-script detector that forces a rewrite |
| 5 | Agent skipped the cross-sell | A one-time nudge in `get_order_summary` if it wasn't offered |
| 6 | Order confirmed on "Nahi, bas" | `confirm_order` requires a clear yes in the retailer's own words |
| 7 | "Thoda zyada" turned into 10 | Quantity must actually be said (or accepted from a proposal) |
| 8 | "Chhoti bottle" guessed as a pack | Ambiguity check returns the options instead |
| 9 | Agent said "I've logged it" without logging | Said-but-not-done claim check |
| 10 | Invented selling points | Data-based `_pitch` reasons; prompt forbids invented claims |
| 11 | Browser voice read only English words | Server-side neural voices (edge-tts) |
| 12 | Slow replies | Faster models first, 8 s timeout, sentence streaming, filler phrase |
| 13 | "Internal server error" in Telugu when all quotas ran out, and End didn't work | Clear 503 message, turn rollback, AI-free hang-up |
| 14 | Mic cut the retailer off mid-sentence; only the last fragment was kept | Continuous recognition, pause setting, all fragments joined |
| 15 | Long orders very slow (two tool calls per item) | Batch `set_order_items` |
| 16 | Groq's 8k-tokens-per-minute limit | Prompt trimmed ~30%, older tool results shortened, short-wait retry |
| 17 | Groq wrote Hindi in Roman letters | Script hints with native examples + rewrite check |
| 18 | Agent added items when the retailer merely said "haan, main hi bol raha hoon" | Acceptance only counts if the agent had just proposed specific numbers |
| 19 | A model produced a malformed tool call | That model is benched for 5 s and the next one answers |
| 20 | Complaint (CS06) became an order; past purchase misreported | Complaint detector + clearer context labels (`past_purchases` vs `suggest_today`) |
| 21 | Unclear speech (CS18): agent answered its own question; "(Waiting for response)" read aloud | Low-confidence guard; stage directions stripped |
| 22 | User feedback: voice sounded rude, too long, repetitive | Polite tone rules, max 2 sentences + 1 question, no-repetition rules, shorter read-back, slower softer voice |
| 23 | Run-on replies: asked, answered itself, leaked "User didn't respond. Need to wait." | Reply cut at the first question, meta text removed, history rewritten to match |
| 24 | Agent couldn't be interrupted | Barge-in with echo filtering, tap-to-interrupt, `interrupted` flag to the agent |
| 25 | **Long orders lost items**: "सफोला गोल्ड 1 लीटर" and "पैराशूट एडवांस्ड जैस्मिन" were treated as ambiguous and silently dropped | Local-script product words normalised (Hindi, Telugu, Tamil, Kannada); best-match scoring; number words in 8 languages. A 7-item order now captures all 7 |
| 26 | Call didn't hang up after the order ("Call ended." was spoken instead) | Automatic `end_call` after confirmation |
| 27 | Two Gemini models rejected the "no thinking" setting and silently retried slowly | Per-model thinking setting; faster Gemini models first |
| 28 | Cross-sell offered for an item already in the order | Prompt rule; code nudge only if not in order |
| 29 | **Identity marked verified during the greeting**, before the retailer spoke | Greeting runs with no tools; `verify_identity` also requires a retailer answer |
| 30 | After shortening replies, the personalised suggestion was sometimes skipped | `verify_identity` result tells the agent what to say next (required) |
| 31 | Data stored in flat files | SQLite database with proper tables, transactions and persistent stock |
| 32 | Interface felt plain; no sense of priority or progress | Redesigned console with priority tags, pre-call brief, tracker, visualizer, summaries and the Insights dashboard |

---

## 18. Scaling to 5 lakh outlets a day (Deliverable B)

Full plan in [docs/SOLUTION.md §2.4](SOLUTION.md). Summary:

**Load:** 5 lakh calls a day (+~1.5 lakh retries), ~2.5 minutes each. 40% of retailers prefer
17:00–19:00, so ~2 lakh calls fall in that window. That means **about 6,000 concurrent phone
channels** and **about 450 AI requests a second** at peak, the work of about 5,000 telecallers.

**What changes from the prototype:**
1. **Stateless call workers** behind a load balancer; call state in Redis instead of server memory.
2. **Streaming voice pipeline** (telephony media streams → streaming STT → token streaming →
   streaming TTS) for under-1-second responses and native barge-in.
3. **Dialer and scheduler:** turns the daily plan into dial attempts inside each window, respects
   calling hours and DND, retries, and **flattens the evening peak**.
4. **Inventory holds in the distributor system (DMS)** during the call, so two calls can't sell the
   same last units (the prototype does this in a SQLite transaction).
5. **AI cost and capacity:** prompt caching of the fixed instructions and catalogue, a per-retailer
   context of ~1,500 tokens, a small model for routine turns and a large one for edge cases,
   provisioned throughput from at least two providers.
6. **Postgres** with the same schema; orders and tasks published as events to OMS / CRM / data
   warehouse.
7. **Region-wise rollout** in waves after a ~2,000-outlet pilot (25,000 → 1 lakh → 2.5 lakh → 5 lakh outlets), each gated on
   conversion, order-error and complaint rates.
8. **Observability:** live dashboard (like the Insights tab, at scale), failover and latency
   monitoring, daily sampled human QA of transcripts.

---

## 19. Business impact (Deliverable D)

Full assessment in [docs/SOLUTION.md §4](SOLUTION.md). Highlights (*data* = from the workbook,
*assumption* = to be validated in a pilot):

| Metric | How the agent moves it | Indicative size |
|---|---|---|
| Calling productivity | Unlimited parallel calls, each in the retailer's window | ~5,000 telecallers' capacity at 5-lakh scale (*assumption: 100 calls/person/day*) |
| Retailer engagement | Called on time, in their language, about what is actually running low; complaints captured | Retailers order ~2.2×/month (*data*); fewer missed cycles |
| Order conversion | Calls timed to the purchase cycle; quantities sized to real sales; no out-of-stock lines | Target +5 to +10 points vs today (*assumption*) |
| Average order value | One data-backed cross-sell per call; trade-ups | A cross-sell averages ₹722 = 11.4% of the ₹6,336 typical order (*data*); ~+3% AOV at 25–30% acceptance |
| Assortment penetration | Cross-sells target brands and SKUs the outlet doesn't stock | Outlets buy 10 of 20 SKUs today (*data*) |
| Fewer failed orders | Stock checked before suggesting and before confirming | 80 of 1,000 usual retailer-SKU lines are out of stock at the distributor (*data*) |
| Cost per order | Automated minutes vs loaded human cost | Measured in the pilot |
| Market intelligence | Competitor offers and unmet demand logged as structured insights | A new daily data feed |

**Pilot design:**
- **Scope and design:** 2 distributors, ~2,000 outlets, 2 languages, 8 weeks, randomised against
  human-called control outlets.
- **Primary metrics:** conversion, AOV, lines per order, cost per order.
- **Guardrail metrics:** complaints, order errors, opt-outs, satisfaction.

---

## 20. Roadmap to production (Deliverable E)

| Phase | Timeline | Scope |
|---|---|---|
| 0. Prototype | Done | This repository |
| 1. Pilot-ready | 6–8 weeks | Indian telephony with registered caller IDs; DMS / OMS / CRM integration; consent and DND checks; call recording with disclosure; streaming voice under 1 s; Odia and Assamese voices; human QA console |
| 2. Pilot | 8 weeks | Controlled A/B test; weekly tuning from transcripts; speech vocabulary trained on real calls |
| 3. Scale-up | 3–6 months | Region-wise waves to 5 lakh outlets a day; peak-window balancing; second AI provider; cost optimisation |
| 4. Intelligence | Ongoing | Demand forecasting per outlet-SKU; schemes and credit limits from the sales system; WhatsApp order summary; inbound ordering; salesperson co-pilot |

**Production requirements:**
- **Compliance:** TRAI telemarketing rules (registered headers, calling hours, DND/NCPR); DPDP Act
  2023 (consent, purpose limitation, retention); AI disclosure on every call; instant opt-out.
- **Integrations:** idempotent order creation (one order per call even on retries).
- **Reliability:** contracted AI and voice capacity with SLAs.
- **Quality:** an automated evaluation suite (like `run_scenarios.py`) on every prompt or model change.
- **Security:** secrets in a vault; PII masking in logs; role-based transcript access.

---

## 21. Real phone calls with Twilio (optional)

The same agent can talk over a real phone line. Twilio's speech recognition and Google voices
handle speech in the retailer's language. A trial account can only call **your own verified
number**, which keeps it consent-based as the brief requires.

1. Create a Twilio trial account, verify your own mobile number and get a Twilio phone number.
2. In the Twilio console, *Voice → Settings → Geo permissions*, enable calls to your country.
3. Expose your local server to the internet: `ngrok http 8000`, and copy the `https://…` address.
4. In `.env` fill in `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER` (your Twilio
   number), `DEMO_PHONE_NUMBER` (your verified phone), `PUBLIC_URL` (the ngrok address) and
   optionally `DEMO_RETAILER_ID` (default R003). Restart the server.
5. Place the call:

   ```bash
   curl -X POST localhost:8000/api/twilio/call -H 'content-type: application/json' -d '{"retailer_id":"R003"}'
   ```

Your phone rings; after Twilio's short trial notice the agent greets you as it would the retailer.
Each of your answers is sent to `/twilio/gather`, and the reply is spoken back.

---

## 22. Troubleshooting

| Problem | What to do |
|---|---|
| "AI service unavailable" or long thinking | Free-tier limits; the app fails over by itself. Wait 20–30 s and press Enter to resend (your text is kept). Adding both keys helps; Groq's paid tier removes the limit |
| Mic doesn't work | Use Chrome or Edge; allow the microphone (padlock icon in the address bar); or just type |
| It cuts me off mid-sentence | ⚙ → *Wait after I stop talking* → 2 s or 3 s (default 0.8 s); or tap 🎙 when you finish |
| The agent interrupts itself | Its voice is leaking into the mic: use headphones, lower the speaker volume, or turn off ⚙ → *Barge-in* |
| No voice | ⚙ → *Agent voice* on; check system volume; the transcript is always shown |
| Changes don't show | Restart the server, then hard-refresh with Cmd+Shift+R (Ctrl+Shift+R on Windows) |
| Stock looks used up after many tests | Stop the server, `.venv/bin/python scripts/reset_db.py`, start again |
| "Do-not-call" retailer won't dial | That's intended; ⚙ → *Override do-not-call* for testing |
| Want a clean slate for a demo | Back up `data/marico.db`, then `scripts/reset_db.py --all` |

---

## 23. Data observations and assumptions

- The workbook's README says 100 inventory rows and 20 scenarios; it actually has **200 inventory
  rows** (10 distributors × 20 SKUs) and **19 scenarios** (CS01–CS19).
- **"Today" is 20 November 2026**, from `Order_Date + Days_Since_Last_Order`, which agrees across the
  history.
- Exactly one purchase-history row per retailer-SKU pair (10 SKUs per retailer), so units-left uses
  last quantity, monthly average and days since the order.
- No box/carton/case conversions exist, so the agent always asks how many pieces a box is. "Darjan" /
  dozen = 12.
- Saffola Gold quantities in litres are read as 1-litre packs, per the README unit rule.
- Odia and Assamese (10% of retailers) have no reliable free speech support: Hindi greeting, English
  offered.
- Order values use the **distributor billing price**; MRP is shown only as reference.
- Confirmed orders reduce stock in the database to simulate allocation; `reset_db.py` restores it.

---

## 24. Known limitations

- **Free AI tiers** have per-minute and daily limits, so a fast conversation can occasionally pause
  for a few seconds. Paid tiers remove this.
- **Browser speech recognition** quality varies with accent, noise and microphone, and it needs
  Chrome or Edge. Production would use streaming STT with a custom vocabulary of brand names.
- **Barge-in on speakers** can occasionally trigger on the agent's own echo. Headphones avoid it.
- **Turn latency** is roughly 1–3 seconds on free tiers (more when rate-limited), versus under 1
  second with a production streaming pipeline.
- **Single-server prototype:** live calls are kept in memory, so restarting the server ends ongoing
  calls (stored records are safe in the database).
- **Twilio path** uses turn-by-turn speech gathering rather than streaming, and needs your own trial
  account to try.
- **No authentication** on the console: it is meant to run locally.

---

## 25. Project structure

```
.
├── README.md                    ← this file
├── Marico_Synthetic_Data.xlsx   ← the challenge data (imported into the database on first start)
├── Marico_Candidate_Challenge (002).docx ← the challenge brief
├── requirements.txt             ← Python dependencies (pinned)
├── .env.example                 ← settings template (copy to .env and add keys)
├── app/
│   ├── server.py                ← FastAPI: pages, call API, TTS, insights, records, Twilio
│   ├── agent.py                 ← prompt, tool-calling loop, reply checks
│   ├── tools.py                 ← call session + the 12 tools and their guardrails
│   ├── understanding.py         ← yes/no, quantities, product matching, complaint detection
│   ├── recommender.py           ← call priority, what/how much, alternatives, cross-sell
│   ├── llm.py                   ← multi-provider AI client with failover
│   ├── languages.py             ← locales, voices, fillers, fallbacks
│   ├── db.py                    ← SQLite schema, import, writes, stock reservation
│   ├── data.py                  ← in-memory master data
│   └── records.py               ← orders / tasks / calls read-write, CSV export
├── static/
│   └── index.html               ← the operator console (HTML + CSS + JS, no build step)
├── scripts/
│   ├── chat.py                  ← text call in the terminal
│   ├── test_rules.py            ← 23 offline rule tests
│   ├── concurrency_test.py      ← several servers, one database: no overselling
│   ├── run_scenarios.py         ← the 19 workbook scenarios against the live agent
│   └── reset_db.py              ← restore stock / clear records
├── docs/
│   ├── SOLUTION.md              ← deliverables B–E in full
│   └── DEMO_SCRIPT.md           ← live demo cheat sheet
├── data/                        ← marico.db is created here (not committed)
└── outputs/                     ← scenario_report.md and other generated files (not committed)
```

**Dependencies** (`requirements.txt`): `fastapi`, `uvicorn` (web server), `openai` (client for Groq,
Gemini and OpenAI), `openpyxl` (reads the workbook), `edge-tts` (neural voices), `python-dotenv`
(settings), `python-multipart` and `twilio` (phone calls). SQLite is built into Python.
