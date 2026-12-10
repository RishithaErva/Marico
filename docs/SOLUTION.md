# AI Telecalling Agent for General Trade: Solution Document

**Deliverables covered:** B. Product and technology architecture (including the plan to scale to
5 lakh outlets a day) · C. Business logic · D. Business impact assessment · E. Future roadmap.
Deliverable A, the working prototype, is the code in this repository (see `README.md`), and
`docs/DEMO_SCRIPT.md` walks through it.

All data used is the synthetic workbook provided with the challenge.

---

## 1. Summary

The prototype is an AI sales representative that calls a General Trade retailer, confirms who it is
speaking to, talks in the retailer's language, and uses that retailer's purchase history and the
distributor's live stock to suggest a sensible replenishment order. It captures and validates the
order, offers one relevant cross-sell, reads the order back, places it only after an explicit
"yes", and writes a structured order record that an order management system (OMS) can consume.
When the call doesn't lead to an order, it still produces something useful: a callback task, a
complaint ticket, a human escalation, a do-not-call flag or a market insight.

**The design principle is "the language model talks, the code decides."** Anything that must never
go wrong is enforced in code, outside the AI model: stock limits, valid SKUs, whole-number
quantities, billing-price totals, read-back before confirmation, explicit confirmation, privacy
before identity is verified, and do-not-call. The model can phrase things well or badly, but it
cannot place an order the business rules don't allow.

**Tested against the workbook's call scenarios:** all 19 `Call_Scenarios` (CS01–CS19) are automated
as scripted conversations against the live agent (`scripts/run_scenarios.py`), and all 19 pass.
Thirty offline rule tests cover the hard limits without any AI model involved, and a concurrency test
runs several server processes against one database (2, 5 and 10 tested) to show stock is never oversold.

---

## 2. Product and technology architecture (Deliverable B)

### 2.1 How a call flows

```
 Retailer's phone / browser mic
            │ speech
            v
 ┌─────────────────────┐   text    ┌──────────────────────────────────────────┐
 │ Speech-to-text      │ ────────> │ Conversation agent (LLM + system prompt) │
 │ (Chrome Web Speech  │           │  - decides what to say next              │
 │  or Twilio Gather)  │           │  - calls tools for every fact or action  │
 └─────────────────────┘           └───────────────┬──────────────────────────┘
            ^                                      │ tool calls
            │ audio                                v
 ┌─────────────────────┐           ┌──────────────────────────────────────────┐
 │ Text-to-speech      │ <──────── │ Tools + business rules (deterministic)   │
 │ (neural voices,     │   reply   │  verify identity · check stock ·         │
 │ 10 Indian languages)│           │  set order line · read back · confirm ·  │
 └─────────────────────┘           │  callback · complaint · escalate · DNC   │
                                   └───────────────┬──────────────────────────┘
                                                   │
                     ┌─────────────────────────────┼─────────────────────────────┐
                     v                             v                             v
           Recommendation engine        Data layer (retailer, product,     Outputs: orders (OMS),
           (what, how much, when,       history, distributor stock,        CRM tasks, call log
            cross-sell)                 preferences)                       with full transcript
```

### 2.2 Technology stack

| Layer | Prototype choice | Why | Production direction |
|---|---|---|---|
| Voice channel | Browser call simulator (FastAPI web app); Twilio phone calls (webhooks written, need a trial account) | Reliable live demo; consent-based real calls on verified numbers only | Indian telephony provider with DLT-registered caller ID, SIP trunking, call recording |
| Speech-to-text | Chrome Web Speech API (browser); Twilio speech recognition (phone), both with Indian locales, including as-IN for Assamese | Free, supports hi-IN, ta-IN, te-IN and others | Streaming STT tuned for Indian languages and code-mixed speech, with a custom vocabulary of brand and SKU names |
| Text-to-speech | Microsoft neural voices via `edge-tts`, streamed sentence by sentence; Google voices on Twilio. Assamese and Odia: Azure Speech's native voices when a key is set (free tier); otherwise Assamese is read by the Bengali voice (same alphabet) and Odia shops are called in Hindi | Natural Hindi and regional voices regardless of the viewer's browser | Licensed neural TTS with a consistent brand voice per language |
| Language model | Google Gemini Flash / Flash-Lite or Groq (`gpt-oss-120b`), whichever `LLM_PROVIDER` names; the other is the automatic backup, with failover across models and providers mid-call (about 1–2 s per turn) | Fast enough for conversation; reliable tool calling; zero cost for the prototype | Contracted enterprise LLM with an SLA, prompt caching, and a smaller fine-tuned model for routine turns |
| Conversation logic | System prompt + 12 tools + code guardrails; tone modelled on a real field rep's call (greeting from Marico, last purchase, "एक छोटा suggestion", one-line read-back); copes with blunt or rude retailers | Keeps the model honest; every action is auditable | Same pattern, plus evaluation harness and A/B testing of prompts |
| Recommendation engine | Deterministic rules in `app/recommender.py` | Explainable, testable, consistent | Rules + demand forecasting model per outlet-SKU |
| Data integration | SQLite database (`data/marico.db`) seeded from the Excel workbook. Stock is **held** while a call takes the order and **allocated** in one locked transaction at confirmation; live call state is saved after every turn. Any number of server processes can share it (tested with 2, 5 and 10 at once) | Real SQL tables and constraints with zero setup; queryable with any SQL tool | Postgres (same schema) behind APIs to DMS (distributor stock), OMS (orders), CRM (tasks), consent / DND registry |
| Outputs | SQL tables `orders`, `order_lines`, `tasks`, `calls` (with transcript); CSV export | Easy to query, report on and import | Events on a message queue into OMS / CRM / data warehouse |
| Scheduling | Call-back reminders: "shaam 5 baje call karna" becomes a task due today 17:00; the console pops it up when due and moves the shop to the top | Retailers who are busy get called back when they asked | Dialler that places call-backs automatically within calling hours |

### 2.3 Guardrails enforced in code

| Risk | Guardrail |
|---|---|
| Order more than distributor stock | `set_order_item` rejects it and returns the available quantity; stock is re-checked and allocated again when the order is confirmed |
| Out-of-stock item ordered | Rejected, with up to two in-stock alternatives (same product in another pack first) |
| Invented or wrong SKU | Only catalogue SKU_IDs are accepted |
| Agent guesses a quantity ("thoda zyada") | A quantity is rejected unless the retailer said a number, "same as last time", or said yes right after the agent proposed specific quantities |
| Slow multi-item orders | The whole order is validated in one tool call (`set_order_items`), each line checked separately, so a 5-item order costs one round-trip, not five |
| Product added that the retailer never asked for (a number for one item adding the other suggested items) | A line is accepted only if the retailer named that product, agreed to the agent's mention of it, or asked for "same as last time" |
| Two calls (on any number of servers) sell the same last units | Stock is held per call inside a locked transaction; confirmation re-checks and allocates atomically; holds lapse after 15 minutes if a call dies |
| The same shop dialled twice at once | Refused: the shop is already on a live call |
| Agent guesses a product ("Parachute small bottle") | If the retailer's words match several SKUs, the line is rejected and the options are returned for the agent to ask about |
| A complaint about a past delivery ("12 ki jagah sirf 8 bheje") is mistaken for a new order | Complaint wording is detected in code: order changes are blocked and the agent is directed to log the complaint first |
| Quantity in boxes, cartons or peti ("10 box") | No box-to-piece conversion in the data: the line is rejected in code until the retailer says how many pieces |
| Rude or blunt replies | A clear yes inside a grumble still counts ("faltu time waste mat karo, haan theek hai confirm"); "yes, but not now" doesn't; a complaint and an order in one breath are both handled |
| Unclear speech turned into an order | When speech recognition is unsure, order changes are blocked until the retailer repeats or confirms |
| Order confirmed without the retailer agreeing | `confirm_order` reads the retailer's actual last words and requires a clear yes |
| Order changed after the read-back | Confirmation is blocked until the full order is read back again |
| Private data given to the wrong person | Purchase history is only released after `verify_identity(confirmed=true)` |
| Calling a do-not-call retailer | The server refuses to start the call |
| Agent says it did something it didn't | After each turn, a check compares claims ("I've logged your complaint") with the tools actually called and makes the model do it |
| Invented discounts or selling points | No discount tool exists; cross-sell reasons are generated from data and passed to the model |
| Reply in the wrong script (Hindi in Roman letters, Bengali letters in a Telugu reply) | Detected in code and rewritten before it is spoken, since the voice would mispronounce it |
| AI provider overloaded or out of quota | Automatic failover across models and providers; a short spoken "ji, ek second" covers the wait; hang-up always works without the AI |

### 2.4 Roadmap to 5 lakh outlets called in a day

**Sizing the load.** Assumptions, to be validated in a pilot: an average call lasts 2.5 minutes,
and about 70% of calls connect on the first attempt. Calls follow the preferred-window pattern
in the data: 40% of retailers prefer 17:00–19:00, 29% 12:00–14:00, 19% 15:00–17:00 and 12% 10:00–12:00.

| Quantity | Estimate |
|---|---|
| Calls per day | 5,00,000 (plus about 1.5 lakh retries for unanswered calls) |
| Talk time per day | about 12.5 lakh minutes |
| Calls in the busiest window (17:00–19:00) | about 2,00,000 in 120 minutes |
| Peak simultaneous calls | about 4,200 in conversation; plan for **about 6,000 concurrent channels** including ringing and retries |
| AI model requests at peak | about 16 requests per call over 2.5 minutes, so about **450 requests per second** |
| Equivalent human team | at an assumed 100 calls per telecaller per day, about **5,000 telecallers** |

**Architecture changes needed for that scale:**

1. **Stateless call workers** behind a load balancer. The prototype already works this way: call state is
   saved in the database after every turn, so any server can take any turn. At scale the store moves to
   Redis or Postgres so many machines can share it.
2. **Streaming voice pipeline** (telephony media streams → streaming STT → LLM token streaming →
   streaming TTS). This brings the gap between the retailer finishing and the agent speaking from
   the prototype's 1–3 seconds (longer when free tiers are congested) to under 1 second, and
   supports barge-in (the retailer interrupting).
3. **A dialler and scheduler** that turns the daily call plan into dial attempts within each
   retailer's window, respects regulatory calling hours and DND status, retries unanswered calls,
   and **flattens the evening peak** by moving flexible retailers into quieter windows.
4. **Inventory reservation via the distributor system (DMS)** with short-lived holds during the
   call, so two calls can't sell the same last units. The prototype already does this (holds plus atomic
   allocation in SQLite, `scripts/concurrency_test.py`); production does the same against the DMS.
5. **AI cost and capacity controls:** prompt caching of the fixed instructions and catalogue; a
   retailer-specific context of about 1,500 tokens instead of the whole catalogue; a small, cheap
   model for routine turns and a larger one for complaints and edge cases; provisioned throughput
   with at least two providers.
6. **Region-wise rollout** in waves of increasing size after the pilot (about 2,000 outlets), for example 25,000 → 1,00,000 → 2,50,000 →
   5,00,000 outlets. Each wave adds languages and distributors and only proceeds if conversion,
   error rate and complaint rate stay within agreed thresholds.
7. **Observability:** a live dashboard of calls, conversion, average order value, failovers,
   latency and escalations; sampled human QA review of transcripts every day.

---

## 3. Business logic (Deliverable C)

The rules below are implemented in `app/recommender.py` and `app/tools.py`. Worked examples use
retailer **R003, Friends Provisions, Delhi** (12-day purchase cycle, distributor D001).

### 3.1 When to call a retailer

Each day every retailer is scored:

- **Due ratio** = days since the retailer's most recent order ÷ their purchase cycle
  (`Purchase_Frequency_Days`).
- **Call** if the due ratio is at least 0.8, or if any regular SKU is estimated to be sold out.
- Orders taken by the agent count too: a shop that ordered on our call today is **not** due again
  ("ordered today on our call; next order due in about N days"), and on the next call the agent's
  "last time" is that order, not the older workbook history.
- **Skip** if `Do_Not_Call_Flag` is Yes (R001, R025, R082), or if the retailer asks during a call
  not to be called again.
- **Wait** otherwise.
- **Priority** = due ratio × expected order value. Calls are placed inside the retailer's
  `Preferred_Calling_Window`, highest priority first.
- Calls that end in a callback request are re-queued for the time the retailer asked for.

With this snapshot, 97 retailers are due and 3 are skipped (do-not-call).

### 3.2 What products to recommend

1. **Replenishment first.** For each SKU the retailer already buys, estimate what is left on the
   shelf:

   `units left ≈ last order quantity − average monthly quantity × days since last order ÷ 30`

   SKUs are ranked by how likely they are to have run out, then by monthly value. The agent
   mentions the top one or two; it doesn't read out a list.
2. **Only what the distributor can supply.** Recommendations are checked against the retailer's
   own distributor (from `Retailer_Master`), never another one.
3. **Out of stock:** offer at most one in-stock alternative, preferring the same product in another
   pack size, then the same brand and category, then the same category. Never push.

### 3.3 How much to recommend

**The agent never proposes a quantity to the retailer.** Like a field rep, it mentions what they bought last
time, asks how many they want, and for a new product asks "would you like to try it?" and then "how many?".
Internally the system still estimates a quantity, used to rank whom to call and to estimate each call's
expected order value:

`suggested quantity = ⌈ average monthly quantity × purchase cycle ÷ 30 ⌉ − estimated units left`,
then never below the minimum order quantity and **never above available distributor stock**.

*Example:* R003 sells about 12 Parachute 500 ml a month on a 12-day cycle, and the last order of 6
is estimated to be sold through, so the suggestion is ⌈12 × 12 ÷ 30⌉ = **5 pieces**. In this
snapshot, 58 of the recommendations across all retailers were capped by distributor stock. Those
are orders that would otherwise have failed or been short-shipped.

For a cross-sell item the retailer has never bought, the planning estimate is a small trial (about a week's
sales of the outlet's typical SKU, at least 2 units); on the call, the retailer decides the number.

### 3.4 When to cross-sell

- **Once per call, after the retailer has finished their own items and before the read-back.**
  Never at the start, never repeated after a "no".
- **Which item:** the `Cross_Sell_Opportunity` in `Retailer_Preferences` decides (Parachute 200 ml
  → 500 ml trade-up; Saffola Gold replenishment; Livon / Set Wet personal care; Saffola Oats). If
  that item is out of stock or already in the replenishment list, the fallback is a product from a
  preferred brand the outlet doesn't stock yet. Every retailer in the data gets one relevant
  suggestion.
- **The reason given is factual and comes from the data.** For example, the 500 ml Parachute
  works out to ₹0.35 per ml against ₹0.42 for 200 ml at billing price, or "you already sell
  Saffola Gold 1 litre". The agent is not allowed to invent margins, schemes or popularity claims.
- Skip the cross-sell when the call is about a complaint, the retailer is in a hurry, or they have
  declined to order.

### 3.5 When to escalate to a human

| Trigger | Action |
|---|---|
| Retailer asks for a person | Escalation ticket to the area sales representative; never obstruct |
| Complaint about a previous order (wrong quantity, damaged goods, billing) | Complaint ticket with id read out; escalate if the retailer is upset or asks for credit or refund |
| Discount, scheme or credit request | No discount is promised; offer a representative callback |
| Legal, payment dispute, or abusive or very angry caller | Escalate with high urgency and end politely |
| The agent can't understand after repeated attempts, or the language is unsupported | Callback by a human who speaks the retailer's language |
| Wrong person answered | No details disclosed; ask when the owner is available, or end the call |

---

## 4. Business impact assessment (Deliverable D)

Numbers marked *assumption* must be confirmed in a controlled pilot (see 4.2). Numbers marked
*data* come from the synthetic workbook.

### 4.1 Expected impact by metric

| Metric | How the agent moves it | Indicative size |
|---|---|---|
| **Calling productivity** | Unlimited parallel calls, each placed in the retailer's preferred window; no idle time between calls | One system replaces the capacity of ~5,000 telecallers at the 5-lakh scale (*assumption: 100 calls per person per day*) |
| **Retailer engagement** | Called on time, in their own language, at their preferred hour, about the items actually running low; complaints are captured instead of lost | Retailers in the data order about 2.2 times a month (*data*). Missing fewer of those cycles is the lever. |
| **Order conversion** | Called when stock is likely to be low; recommendations sized to their real sales; no failed lines for out-of-stock items | Target: +5 to +10 percentage points over the current tele-calling baseline (*assumption, to be tested*) |
| **Average order value** | One data-backed cross-sell per call; trade-ups to larger packs | A cross-sell averages ₹722, which is 11.4% of the typical order value of ₹6,336 (*data*). At a 25–30% acceptance rate that is about **+3% AOV** before any trade-up effect. |
| **Assortment penetration** | Cross-sells target brands and SKUs the outlet doesn't stock yet | Each outlet buys 10 of the 20 SKUs today (*data*), so there is room to grow lines per outlet |
| **Cost per order** | Cost per minute of an automated call stack is a fraction of a loaded human cost; no training or attrition | To compute in the pilot as (telephony + STT + TTS + LLM cost per call × calls) ÷ orders, compared with the current fully loaded tele-calling cost |
| **Fewer failed orders** | Stock checked before suggesting, again before confirming | 80 of 1,000 usual retailer-SKU lines are out of stock at the retailer's distributor in this snapshot (*data*). Today those become failed or short-shipped lines. |
| **Market intelligence** | Competitor promotions and requests for products we don't sell are logged as structured insights | A new, daily data feed from the field |

### 4.2 How to prove it: pilot design

- **Scope:** 2 distributors, about 2,000 outlets, 2 languages, 8 weeks.
- **Design:** randomly split outlets into AI-called and human-called (control) groups, matched on
  segment, outlet type and historic sales.
- **Primary metrics:** order conversion per call, average order value, lines per order, cost per
  order.
- **Guardrail metrics:** complaint rate, escalation rate, order error rate (orders corrected or
  returned), opt-outs, retailer satisfaction score.
- **Go / no-go:** scale only if conversion and AOV are at least as good as control, and order error
  and complaint rates are no worse.

---

## 5. Future roadmap: prototype to production (Deliverable E)

| Phase | Timeline (indicative) | Scope |
|---|---|---|
| **0. Prototype** (this submission) | Done | End-to-end agent, guardrails, recommendations, 11 languages, browser call console (Twilio phone webhooks written, live calls planned), multi-server concurrency, call-back reminders, scenario test suite |
| **1. Pilot-ready** | 6–8 weeks | Indian telephony with registered caller IDs; integrate the distributor DMS (live stock), OMS (orders) and CRM (tasks); consent and DND checks; call recording with disclosure; streaming voice pipeline under 1 second; licensed Odia and Assamese speech recognition; human QA console |
| **2. Pilot** | 8 weeks | Controlled A/B test (section 4.2); weekly prompt and rule tuning from transcripts; train STT vocabulary on real calls |
| **3. Scale-up** | 3–6 months | Region-wise waves to 5 lakh outlets a day; peak-window load balancing; second AI provider for resilience; cost optimisation |
| **4. Intelligence** | Ongoing | Demand-forecasting model per outlet-SKU replaces the rule of thumb; schemes and credit limits from the sales system (never invented by the AI); WhatsApp follow-up with order summary; inbound ordering on the same agent; salesperson co-pilot mode |

### Requirements for production

- **Compliance:** TRAI telemarketing rules (registered headers, calling hours, DND / NCPR check);
  India's DPDP Act 2023 (consent, purpose limitation, retention of recordings and transcripts); clear
  AI disclosure at the start of every call; an easy opt-out that sets do-not-call immediately.
- **Integrations:** DMS stock and stock reservation; OMS order creation with idempotency (one order
  per call even on retries); CRM tasks for callbacks, complaints and escalations; pricing and
  schemes from the sales system.
- **Reliability:** contracted AI and voice capacity with SLAs, at least two providers, graceful
  degradation (hand over to a human queue if AI is unavailable).
- **Quality:** an automated evaluation suite (like `scripts/run_scenarios.py`) run on every prompt or
  model change; daily sampled human review; monitoring of hallucination and order-error rates.
- **Security:** secrets in a vault; role-based access to transcripts; PII masking in logs.

---

## 6. Data observations and assumptions

- The workbook's README says 100 inventory rows and 20 scenarios; the workbook has **200 inventory
  rows (10 distributors × 20 SKUs) and 19 scenarios** (CS01–CS19).
- The "as of" date is taken as **20 November 2026**, from `Order_Date + Days_Since_Last_Order`,
  which agrees across the purchase history.
- Purchase history has exactly one row per retailer-SKU pair (10 SKUs per retailer), so the units-left
  estimate uses last quantity, average monthly quantity and days since the last order.
- No box, carton or case conversions are provided, so the agent always asks how many pieces a "box"
  means (scenario CS07). "Darjan" or "dozen" is treated as 12.
- Saffola Gold quantities in litres are read as 1-litre packs, per the README unit rule.
- Odia and Assamese (10% of retailers) have no free browser voices. With an Azure Speech key (free
  tier) the agent speaks both natively; without it, Assamese is read by the Bengali voice and Odia
  shops are called in Hindi with English offered. Production needs a vendor that also recognises both well.
- Confirmed orders reduce stock in the SQLite database to simulate allocation; `scripts/reset_db.py`
  restores the workbook values.
- The prototype uses free AI tiers, which have daily and per-minute quotas and occasional overload
  (observed during testing: Gemini returned "overloaded" for all models for periods of time; Groq
  allows about 8,000 tokens per minute per model). Production would use contracted capacity
  (section 2.4).
