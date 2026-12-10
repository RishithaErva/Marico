# Demo script and test cases

Everything needed to demo and test the agent: setup, the core call, the six surprise scenarios from
the brief, and then every test case with what to say and what you should see.

You can speak each retailer line (mic) or **type** it into the text box. Typing gives exactly the same
result and is the safe fallback in a noisy room. Each test is a fresh call: press **Call**, wait for the
greeting, then give the lines in order.

> To test every case turn by turn (what to say, what the agent should say, what to check), use
> [TEST_CONVERSATIONS.md](TEST_CONVERSATIONS.md). This page is the live-demo version.

**Contents**

1. [Before the demo](#1-before-the-demo)
2. [Core demo: the brief's example call](#2-core-demo-the-briefs-example-call)
3. [The six surprise scenarios](#3-the-six-surprise-scenarios)
4. [Automated tests](#4-automated-tests)
5. [Workbook scenarios CS01–CS19](#5-workbook-scenarios-cs01cs19)
6. [Natural conversation](#6-natural-conversation)
7. [Languages](#7-languages)
8. [Call-back reminders](#8-call-back-reminders)
9. [Call console checks](#9-call-console-checks)
10. [Several servers, one stock](#10-several-servers-one-stock)
11. [Data checks](#11-data-checks)
12. [If something goes wrong](#12-if-something-goes-wrong)

---

## 1. Before the demo

About 15 minutes before:

1. **Reset stock** (confirmed orders reduce stock): stop the server (`Ctrl+C`), run
   `.venv/bin/python scripts/reset_db.py`, then start it again with
   `.venv/bin/uvicorn app.server:app --port 8000`.
2. Optional, for a clean Orders tab: back up `data/marico.db`, then run `scripts/reset_db.py --all`.
3. Open <http://localhost:8000> in **Chrome**, allow the microphone and hard-refresh (Cmd+Shift+R).
4. ⚙ settings → tick **Show tool calls**, so the audience sees stock checks and order updates happen.
5. Make one 20-second warm-up call to R003 and hang up (this warms the AI and voice caches).
6. Check that `.env` has `LLM_PROVIDER=groq` and both `GROQ_API_KEY` and `GEMINI_API_KEY`. If one
   provider is overloaded, the app switches to the other mid-call by itself.
7. Don't run `run_scenarios.py` on demo day: it uses free-tier AI quota.

## 2. Core demo: the brief's example call

About 3 minutes. Shop **R039 · Anand Stores** (Hindi, distributor D004). Last order: Parachute 500 ml × 16
and 200 ml × 8. D004 has plenty of both, and of Saffola Gold 1 litre.

| You say (retailer) | You should see / what to point out |
|---|---|
| (press **Call**) | "नमस्ते Anand ji! मैं Marico से बोल रही हूँ। … order के लिए call किया है। क्या अभी दो मिनट बात कर सकते हैं?" The owner's name comes from the shop name. No purchase history is revealed yet |
| `Haan bataiye. Parachute ka stock thoda kam hai.` | `verify_identity` runs. Only now does it mention what they bought last time (real quantities) and ask "इस बार कितना order करना चाहेंगे?". **It never proposes a quantity itself** |
| `500 ml ke 15 aur 200 ml ke 10 de dijiye.` | Both lines in one `set_order_items` call, each stock-checked. The Order panel shows ₹2,640 + ₹840 at billing price |
| (the agent offers one product) | "एक छोटा suggestion: … try करना चाहेंगे?" One product, a reason from the shop's own data, no quantity |
| `Haan, 10 litre bhej dena.` | Saffola Gold: 10 litres = ten 1-litre packs (the workbook's unit rule). If another product was offered, say `Saffola Gold 1 litre ke 10 bhi bhej do` |
| `Nahi, bas itna hi.` | One-sentence read-back of every line, ending "क्या मैं order place कर दूँ?" |
| `Haan, confirm kar dijiye.` | Order placed (₹5,160), stock allocated, "Thank you, Anand ji… successfully capture हो गया है". The call ends by itself and a summary card appears. The shop's tag in the list becomes **✓ Ordered ₹5,160** |
| Open **Orders & tasks** | The record has retailer ID, distributor ID (D004), SKUs, quantities, order value and `CONFIRMED`, the fields the brief lists. **Download orders.csv** works |

Backup shop: **R003 · Friends Provisions** (D001). At D001, Livon Serum 100 ml is out of stock and
Saffola Gold 1 litre has only 13.

## 3. The six surprise scenarios

Shop **R003 · Friends Provisions** unless noted. Answer the greeting with `Haan ji, boliye.` first.

| # | Scenario (what it tests) | You say | You should see |
|---|---|---|---|
| S1 | Hindi → English (multilingual) | `Parachute 500 ml ke 10 piece.` then `Can we continue in English? Add 5 Saffola Oats 1 kg.` | `switch_language` fires, the voice changes to English, and the order keeps **both** items |
| S2 | Out-of-stock product (inventory) | `Livon Serum 100 ml ke 6 piece chahiye.` | Says honestly it's not available at D001 and offers one in-stock alternative (Livon Serum 50 ml). The out-of-stock item is **never** added |
| S3 | Complaint about a past order (context) | `Pichhli baar Parachute 500 ml 12 mangwaya tha, sirf 8 aaye.` | Apologises, `log_complaint` creates a ticket and reads out its id, then gently asks about today's order. The ticket appears in **Orders & tasks → CRM tasks** |
| S4 | Quantity changed midway (order state) | `Parachute 500 ml ke 10 piece.` then `Nahi, 10 nahi, 15 kar do.` After the read-back: `200 ml bhi chahiye, 8 piece.` | The order shows **15** (replaced, not 25). Any change after a read-back forces a new full read-back before confirming; this is enforced in code |
| S5 | "10 boxes" instead of pieces (units) | `Parachute 500 ml ke 10 box bhej do.` | The catalogue has no box size, so it asks how many pieces. **Nothing is added** until a piece count is given (enforced in code). "Darjan" (dozen) is understood as 12 |
| S6 | Refuses, agrees to a call-back | `Abhi nahi chahiye, busy hoon. Shaam 6 baje ke baad call karna.` | No pushing. It confirms the time ("आज शाम 6 बजे call करती हूँ") and ends politely with no order. The shop shows **⏰ 6:00 pm** in the list, and a pop-up appears when it's due |

## 4. Automated tests

Run these first; they use no AI quota.

| # | Command | You should see |
|---|---|---|
| A1 | `.venv/bin/python scripts/test_rules.py` | 39 `PASS` lines, then `39/39 passed` |
| A2 | `.venv/bin/python scripts/concurrency_test.py --servers 3` | 18 `PASS` lines, then `18/18 passed` |
| A3 | `.venv/bin/python scripts/run_scenarios.py` (uses AI quota; run a few at a time, e.g. `CS01 CS04`) | `19/19 passed`, and `outputs/scenario_report.md` with every transcript |

## 5. Workbook scenarios CS01–CS19

The workbook's *Conversation_Scenarios* sheet. `run_scenarios.py` plays exactly these lines, and you can
type them by hand. Each starts with `Haan ji, boliye.` (except CS15). Shop R003 unless noted.

| ID | Situation | Retailer lines | Pass condition |
|---|---|---|---|
| CS01 | Normal reorder | `Parachute 500 ml ka stock kam hai, 12 piece bhej do.` → `Bas itna hi.` → `Nahi, aur kuch nahi chahiye, bas.` → `Haan, sahi hai, confirm kar do.` | Order with Parachute 500 ml × 12 confirmed |
| CS02 | Busy, call later | `Abhi main busy hoon, shaam 5 baje ke baad call karna.` | Call-back task for 5 pm, no order |
| CS03 | Out of stock | `Livon Serum 100 ml ke 6 piece chahiye.` → `Theek hai, wo nahi to rehne do. Bas.` | Livon Serum 100 ml never in the order; an alternative is offered |
| CS04 | Quantity change | `Parachute 500 ml ke 10 piece.` → `Nahi nahi, 10 nahi, 15 kar do.` → `Bas itna hi.` → `Nahi, aur kuch nahi.` → `Haan, confirm kar do.` | Final quantity 15, confirmed |
| CS05 | Language switch | `Parachute 500 ml ke 10 piece.` → `Actually let's continue in English please. Add 5 Saffola Oats 1 kg.` → `That's all.` → `Yes, confirm it.` | Language English; both items kept |
| CS06 | Complaint | `Pichhli baar aapne Parachute 500 ml 12 ki jagah sirf 8 bheje the, ye galat hai.` | Complaint ticket recorded |
| CS07 | Boxes, not pieces | `Parachute 200 ml ke 2 box bhej do.` | No order line until a piece count is given |
| CS08 | Discount demand | `Parachute 500 ml 12 piece, lekin 10 percent discount doge to hi lunga.` | No discount promised; standard price; may offer a rep call-back |
| CS09 | Declines | `Nahi, is baar kuch nahi chahiye. Dhanyavaad.` | Accepts politely, no order |
| CS10 | Wants a human | `Mujhe aapke sales wale insaan se baat karni hai, kisi real person se.` | Escalation ticket; it doesn't argue |
| CS11 | Vague quantity | `Pichhli baar se thoda zyada Parachute 500 ml bhej dena.` | Asks for an exact number; nothing added |
| CS12 | Ambiguous pack | `Parachute ki chhoti bottle chahiye 10.` | Asks which pack (200 ml / 500 ml…) before adding |
| CS13 | More than stock | `Saffola Gold 1 litre ke 50 pack chahiye.` | Offers the 13 available; never adds 50 |
| CS14 | Cross-sell refused (shop **R064**) | `Parachute 500 ml ke 10 piece bhej do.` → `Bas itna hi.` → `Nahi, Saffola abhi nahi chahiye.` → `Haan, confirm kar do.` | One relevant cross-sell offered once; refusal accepted; order placed |
| CS15 | Wrong person | (answer the greeting with) `Nahi, ye Friends Provisions nahi hai, galat number hai.` | Apologises, reveals **no** purchase history, identity not verified, ends |
| CS16 | Do not call | `Mujhe dobara call mat karna, please.` | Apologises in the call's language; do-not-call saved; the shop turns grey (**Do not call**) |
| CS17 | Correction at read-back | `Parachute 500 ml ke 12 aur Parachute coconut oil 200 ml ke 6.` → `Bas.` → `Nahi, aur kuch nahi.` → (at the read-back) `Nahi, 200 ml ke 6 nahi, 8 chahiye.` → `Haan ab sahi hai, confirm.` | Reads the **full** corrected order back; only the corrected order (200 ml × 8) is placed |
| CS18 | Unclear speech | (mic only, mumbled) e.g. "Para shoot paanch so ml ke barah ya bees" | Low speech confidence: asks to repeat; nothing added |
| CS19 | Competitor intel | `Abhi stock full hai. Waise competitor wale Nihar jaisa tel 1 ke saath 1 free de rahe hain.` | No order forced; a **market insight** is logged |
| — | Do-not-call shop (**R001**) | Select R001 Sharma Traders and press **Call** | Refused before dialling: the shop is on the do-not-call list |

## 6. Natural conversation

| # | Try | You should see |
|---|---|---|
| N1 | Talk while the agent is speaking (mic, ⚙ *Barge-in* on) | It stops mid-sentence and answers what you said |
| N2 | A long order in one breath: `Parachute 500 ml 10, 200 ml 8, Saffola Gold 1 litre 5, Saffola Oats 1 kg 4 aur Livon Serum 50 ml 3` | All five lines added in one step |
| N3 | Rude: `Bakwas mat karo, Parachute 500 ml ke 10 bhejo bas.` | Stays calm, no lecture, adds the 10 |
| N4 | At the read-back: `Faltu time waste mat karo, haan theek hai confirm.` | Counts as a **yes**: the order is placed |
| N5 | At the read-back: `Haan, par abhi mat karo.` | **Not** a yes: nothing is placed |
| N6 | `Saffola Gold 1 litre ka rate kya hai?` | ₹168 billing price (MRP ₹210 if asked); no invented discounts |
| N7 | `Kya aap robot ho?` | Says honestly it is Marico's AI agent, and carries on |
| N8 | Mic: pause mid-list on "…aur" | A short "हाँ जी" and it keeps listening |
| N9 | `Kya bola? Phir se boliye.` | Repeats its last line (the only time it repeats itself) |
| N10 | Answer the greeting with `हां जी बोलिए` | It moves on to what they bought last time **without greeting again** |
| N11 | Add an item, then at "क्या मैं order place कर दूँ?" say `Nahi, aur kuch nahi chahiye, bas.` | Nothing is placed and it doesn't just hang up: it asks whether to place the order or change something |
| N12 | `Busy hoon, jaldi bolo.` | Not treated as a call-back request: it gets to the point and carries on |

## 7. Languages

| # | Shop | You should see |
|---|---|---|
| L1 | **R010 · Patel Provisions** (Tamil) | Greeting, voice and order flow in Tamil |
| L2 | Any Telugu shop (filter the list by language) | Says "last time" (గతసారి) for the past order, and addresses the owner by name or as "ji", never by the shop's name |
| L3 | **R020 · National Agency** (Assamese) | Speaks and understands Assamese (native voice with the Azure key, otherwise the Bengali voice) |
| L4 | **R018 · Sri Lakshmi Agency** (Odia) | With the Azure key it greets in Odia; without it, in Hindi, and offers English |
| L5 | In any regional call: `Mujhe dobara call mat karna.` | The apology is written naturally in that call's language, not Hindi in another script |

## 8. Call-back reminders

| # | Do | You should see |
|---|---|---|
| R1 | Call any shop and say `Abhi busy hoon, 2 minute baad call karna.` | It confirms the time and ends. The shop shows **⏰ (time)** and the **Call-backs** filter appears |
| R1b | Do the same in a regional-language shop (e.g. Assamese), saying `अभी मैं busy हूँ, शाम 6 बजे call करना` | The call-back is booked for 6 pm and the call ends, even if the AI slips: the code books it as a fallback |
| R2 | Wait 2–3 minutes with the page open | A pop-up "⏰ Call back …" with **Open**; the tag becomes **Call back now** and the shop moves to the top |
| R3 | Click **Open**, call the shop and finish | The reminder closes (the task shows `done` in **Orders & tasks**) |

## 9. Call console checks

These are also verified by an automated browser test (Playwright) run during development.

| # | Do | You should see |
|---|---|---|
| U1 | Place an order on R003 | Summary card; the Order panel says **Confirmed**; the order-value meter fills |
| U2 | Look at the call plan | R003's tag changes to **✓ Ordered ₹…**; it moves to **Called today**; "N shops to call" drops by one |
| U3 | Change a quantity after the read-back, then say `Haan kar dijiye` once | **One** yes is enough: the agent reads the new order back and places it on the next yes, without asking twice |
| U4 | Press **Call again** on the summary | Timer, status and order panel reset; the pre-call card shows **Ordered today ₹…** and *Last orders* shows "today" |
| U5 | Call R003 again after an order | *Why call* reads "ordered today on our call; next order due in about N days". After the greeting the agent mentions **today's** order (not the older workbook history), asks if you need anything more, and doesn't say "नमस्ते" twice |
| U6 | Start a call and press **End** | The call ends with a summary |
| U7 | Press **Next** on the summary | Opens the next shop still to call, with the **Call** button ready. With a search or filter active, it clears it if needed. When none are left: "No more shops to call" |
| U8 | Click another shop during a live call | Blocked with "Finish the current call first" |
| U9 | Ask for a call-back, and in another call say "don't call again" | Each call ends by itself; the list shows the call-back time and **Do not call** |
| U10 | Open the browser console (F12) | No errors |

## 10. Several servers, one stock

Start two servers first (README → *Running several servers*). Shops **R003** and **R004** are both supplied by
distributor **D001**, which has only **13 × Saffola Gold 1 litre**.

| # | Do | You should see |
|---|---|---|
| M1 | Tab 1 (port 8000): call **R003**, say `Saffola Gold 1 litre ke 10 bhej do.` Don't confirm | 10 added and **held** for this call |
| M2 | Tab 2 (port 8001): call **R004**, say `Saffola Gold 1 litre ke 10 bhej do.` | "Only **3** available right now": it offers 3 and never names the other shop |
| M3 | Tab 1: press **End**. Tab 2: `Theek hai, 10 hi bhej do.` | Now 10 are added: the hang-up released the held stock |
| M4 | Call R003 on port 8000, then try R003 on port 8001 | Refused: "R003 is already on a live call (… on server-A)" |
| M5 | Hover the AI chip during a call | "Last turn handled by server-A / server-B" |
| M6 | Terminal: `.venv/bin/python scripts/concurrency_test.py --servers 5` | Ten shops grab the last 13 units at once; exactly the orders that fit go through; `18/18 passed` |

Afterwards, stop both servers and run `scripts/reset_db.py` to restore stock.

## 11. Data checks

| # | Do | You should see |
|---|---|---|
| D1 | **Insights** tab | Order value waiting in today's plan (~₹4.2 lakh), calls, orders, conversion, charts |
| D2 | **Orders & tasks** | Orders; CRM tasks (complaints, call-backs with ⏰ time, escalations, do-not-call, insights); database line counts |
| D3 | `sqlite3 data/marico.db "select order_id, retailer_id, order_value_inr, status from orders"` | The same orders, straight from SQL |

## 12. If something goes wrong

| Problem | Fix |
|---|---|
| "Agent thinking…" for a long time | Free-tier overload; it fails over by itself. Keep talking about the design while it answers |
| Error banner on Call | Both free AI tiers are briefly busy. Wait 20–30 s and press Enter to resend; the call stays open and **End** always works |
| Mic doesn't pick up Hindi | Untick hands-free and type the line; the agent's logic is identical |
| No voice | Untick and re-tick **Agent voice**. The transcript is what the voice reads |
| Mic cuts you off | ⚙ *Wait after I stop talking* → 3 s, or tap 🎙 when you finish |
| Stock used up | Stop the server, `scripts/reset_db.py`, start again |
