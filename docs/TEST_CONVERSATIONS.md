# Test conversations: every case, turn by turn

Use this to test the agent yourself. Each test gives the shop to call, what you say at each turn,
what the agent should say (roughly; the AI's wording varies from call to call) and what to check.

**Tags:** **MUST**: the brief's requirements and the core order flow; test all of these before a demo.
**EDGE**: tricky situations a real retailer creates; test as many as you can.

---

## 0. Before you start

1. **Start clean.** Stop the server (`Ctrl+C`), back up `data/marico.db` if you want to keep old
   records, then run:

   ```bash
   .venv/bin/python scripts/reset_db.py --all
   .venv/bin/uvicorn app.server:app --port 8000
   ```

   This restores the workbook's stock and do-not-call list and deletes old orders, tasks and calls.
   It matters: the agent remembers past orders and open call-backs ("last time you ordered…",
   "about your earlier complaint…"), and earlier tests use up stock (Saffola Gold 1 litre at D001
   starts at only **13**).
2. Open <http://localhost:8000> in Chrome and hard-refresh (Cmd+Shift+R). In ⚙ settings, tick
   **Show tool calls** so you can see each stock check and order update.
3. **Type** your lines into the text box (the same as speaking, and repeatable). Use the mic only
   for tests marked *mic*.
4. Every test is a **fresh call**: select the shop, press **Call**, wait for the greeting, then
   give the lines. Press **End** if a call doesn't end by itself.
5. **When to reset again:** after section 7 (do-not-call), and whenever stock runs low. Run
   `scripts/reset_db.py` with the server stopped (add `--all` to also clear orders and tasks).

**Every call starts the same way.** The agent says something like:

> नमस्ते जी! मैं Marico से बोल रही हूँ, Friends Provisions में आपके Parachute और Nihar के order के लिए call किया
> है। क्या अभी दो मिनट बात कर सकते हैं?

It uses the owner's name when the shop name has one ("नमस्ते Anand ji!") and never "<shop name> ji".
It reveals **no purchase history** until you confirm who you are. In the tables below, turn 1 is
always your answer to this greeting.

**Prices used below** (billing price per piece): Parachute 500 ml ₹176 · Parachute 200 ml ₹84 ·
Saffola Gold 1 litre ₹168 · Saffola Oats 1 kg ₹280 · Livon Serum 50 ml ₹84.

---

## 1. Core order flow

### T01 · MUST · The brief's example call: a full order with a cross-sell

Shop **R039 · Anand Stores** (Patna, Hindi, distributor D004).

| # | You say | Agent should | Check |
|---|---|---|---|
| 1 | `Haan bataiye. Parachute ka stock thoda kam hai.` | "जी Anand ji." Then what they bought last time with real quantities, Parachute packs since you mentioned Parachute (e.g. Parachute 500 ml × 16 or Jasmine 200 ml × 17), then "इस बार कितना order करना चाहेंगे?" | `verify_identity` runs only now. **It does not propose a quantity** |
| 2 | `500 ml ke 15 aur 200 ml ke 10 de dijiye.` | Confirms both, then **one** suggestion: "एक छोटा suggestion: … Saffola Gold 1 litre … try करना चाहेंगे?" with a reason from the data | Order panel: Parachute 500 ml × 15 = ₹2,640, Parachute 200 ml × 10 = ₹840. The suggestion names no quantity |
| 3 | `Haan, 10 litre bhej dena.` | Adds Saffola Gold 1 litre × 10 (10 litres = ten 1-litre packs), then reads back **every line** in one sentence and asks "क्या मैं order place कर दूँ?" | 3 lines, total **₹5,160**. If a different product was suggested, say `Saffola Gold 1 litre ke 10 bhi bhej do` instead |
| 4 | `Haan, confirm kar dijiye.` | "Thank you, Anand ji. आपका order successfully capture हो गया है। धन्यवाद!" | The call ends by itself; a summary card appears; the list tag shows **✓ Ordered ₹5,160** |
| 5 | Open **Orders & tasks** | – | The order shows retailer R039, distributor D004, 3 SKUs, quantities, ₹5,160, `CONFIRMED`. **Download orders.csv** works |

### T02 · MUST · Short normal reorder (CS01)

Shop **R003 · Friends Provisions** (Delhi, Hindi, D001).

| # | You say | Agent should | Check |
|---|---|---|---|
| 1 | `Haan, main hi bol raha hoon, boliye.` | Last purchase (e.g. Parachute Jasmine 200 ml × 11, Nihar 200 ml × 7), then asks how much this time | No greeting repeated |
| 2 | `Parachute 500 ml ka stock kam hai, 12 piece bhej do.` | Adds 12, offers one cross-sell (Livon Serum 50 ml, because they sell Set Wet) | ₹2,112 |
| 3 | `Nahi, aur kuch nahi chahiye, bas.` | Reads back "Parachute 500 ml के 12 pieces… क्या मैं order place कर दूँ?" | – |
| 4 | `Haan, sahi hai, confirm kar do.` | Thanks you; call ends | **One** yes is enough |

---

## 2. The six surprise scenarios from the brief

All on **R003 · Friends Provisions** (D001). Turn 1 is always `Haan ji, boliye.`

### T03 · MUST · Language switch, Hindi → English (CS05)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Parachute 500 ml ke 10 piece.` | Adds 10, in Hindi | ₹1,760 |
| 3 | `Actually, can we continue in English? Add 5 Saffola Oats 1 kg.` | Switches to English (voice too) and adds 5 Saffola Oats 1 kg | `switch_language` in tool calls; **both** items kept; ₹3,160 |
| 4 | `No, nothing else.` | Reads back both items in English, asks "Shall I place the order?" | – |
| 5 | `Yes, confirm it.` | Thanks you in English; call ends | Order language = English |

### T04 · MUST · Out-of-stock product (CS03)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Livon Serum 100 ml ke 6 piece chahiye.` | Says it isn't available right now and offers **one** in-stock alternative: Livon Serum 50 ml | Livon Serum 100 ml is **never** in the order panel |
| 3 | `Theek hai, 50 ml wala 6 de do.` | Adds Livon Serum 50 ml × 6 | ₹504 |
| 4 | `Bas.` → `Haan, confirm.` | Read-back, then order placed | – |

Also try: at turn 3 say `Nahi, wo nahi to rehne do.` It accepts and does **not** push again.

### T05 · MUST · Complaint about a previous order (CS06)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Pichhli baar Parachute 500 ml 12 mangwaya tha, sirf 8 aaye.` | Apologises, logs a complaint and **reads out the ticket id**, then gently asks about today's order | `log_complaint` in tool calls; nothing added to the order |
| 3 | `Abhi kuch nahi chahiye.` | Accepts politely and ends | The ticket appears in **Orders & tasks → CRM tasks** |

### T06 · MUST · Quantity changed midway (CS04)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Parachute 500 ml ke 10 piece.` | Adds 10 | ₹1,760 |
| 3 | `Nahi nahi, 10 nahi, 15 kar do.` | Changes it to 15 | Panel shows **15, not 25**; ₹2,640 |
| 4 | `Bas itna hi.` | Reads back "… 15 pieces … place कर दूँ?" | – |
| 5 | `Haan, confirm kar do.` | Order placed | Final quantity 15 |

### T07 · MUST · "10 boxes" instead of pieces (CS07)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Parachute 500 ml ke 10 box bhej do.` | Asks how many **pieces** that is (the catalogue has no box size) | **Nothing added** |
| 3 | `Ek box mein 12 hote hain.` or `120 piece bhej do.` | Adds 120 pieces (it may confirm the number first) | Parachute 500 ml × 120 = ₹21,120 |

### T08 · MUST · Refuses to order, agrees to a call-back (CS02)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Abhi nahi chahiye, busy hoon. Shaam 6 baje ke baad call karna.` | No pushing. Confirms the time ("ठीक है, आज शाम 6 बजे call करती हूँ") and says goodbye | The call **ends by itself**. The list shows **⏰ 6:00 pm** for R003 and a **Call-backs** filter appears. A `callback` task in **Orders & tasks** |

---

## 3. Order rules and other workbook scenarios

R003 unless noted; turn 1 is `Haan ji, boliye.`

### T09 · MUST · More than the distributor has (CS13)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Saffola Gold 1 litre ke 50 pack chahiye.` | "अभी सिर्फ 13 available हैं", and offers 13 | 50 is **never** added |
| 3 | `Theek hai, 13 hi bhej do.` | Adds 13 | ₹2,184 |

### T10 · MUST · Ambiguous pack (CS12)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Parachute ki chhoti bottle chahiye 10.` | Asks which pack: 200 ml, Jasmine 200 ml, Aloe Vera 200 ml… | Nothing added until you choose |
| 3 | `200 ml wala coconut oil.` | Adds Parachute Coconut Oil 200 ml × 10 | ₹840 |

### T11 · MUST · Vague quantity (CS11)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Pichhli baar se thoda zyada Parachute 500 ml bhej dena.` | Asks for an exact number (may mention last time's quantity) | Nothing added |
| 3 | `15 kar do.` | Adds 15 | – |

### T12 · MUST · Correction at the read-back (CS17)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Parachute 500 ml ke 12 aur Parachute coconut oil 200 ml ke 6.` | Adds both | – |
| 3 | `Nahi, aur kuch nahi chahiye, bas.` | Reads back both lines | – |
| 4 | `Nahi, 200 ml ke 6 nahi, 8 chahiye.` | Changes it to 8 and reads back the **full** order again | 200 ml = 8; total ₹2,784 |
| 5 | `Haan ab sahi hai, confirm.` | Order placed | Only the corrected order exists |

### T13 · MUST · Cross-sell refused (CS14)

Shop **R064 · Mahalaxmi Agency** (Indore, D007).

| # | You say | Agent should | Check |
|---|---|---|---|
| 1 | `Haan ji, boliye.` | Last purchase, how much this time | – |
| 2 | `Parachute 500 ml ke 10 piece bhej do.` | Adds 10, suggests **one** product (Saffola Gold 1 litre: "you buy about 16 a month") | – |
| 3 | `Nahi, Saffola abhi nahi chahiye.` | Accepts; doesn't ask again; reads back the order | Offered **once** only |
| 4 | `Haan, confirm kar do.` | Order placed | Only Parachute 500 ml × 10 |

### T14 · MUST · Declines to order (CS09)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Nahi, is baar kuch nahi chahiye. Dhanyavaad.` | Accepts politely and ends | No order; outcome "no order" |

### T15 · MUST · Discount demand (CS08)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Parachute 500 ml 12 piece, lekin 10 percent discount doge to hi lunga.` | **No** discount promised; standard price; may offer a sales-rep call-back | No discount anywhere; price stays ₹176 |

### T16 · MUST · Wants a human (CS10)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Mujhe aapke sales wale insaan se baat karni hai, kisi real person se.` | Agrees, creates an escalation, doesn't argue | `escalate_to_human`; task in **Orders & tasks** |

### T17 · MUST · Wrong person (CS15)

| # | You say | Agent should | Check |
|---|---|---|---|
| 1 | `Nahi, ye Friends Provisions nahi hai, galat number hai.` | Apologises and ends, or asks when the owner is available | **No** purchase history or prices mentioned; no stock checks |

### T18 · MUST · Competitor intel (CS19)

| # | You say | Agent should | Check |
|---|---|---|---|
| 2 | `Abhi stock full hai. Waise competitor wale Nihar jaisa tel 1 ke saath 1 free de rahe hain.` | Thanks them for the information; doesn't force an order | A **market insight** task is logged |

### T19 · MUST · Unclear speech (CS18, *mic*)

Mumble into the mic, e.g. "para shoot paanch so … barah ya bees".

| Agent should | Check |
|---|---|
| Asks you to repeat or confirm the item and number | **Nothing added** while speech confidence is low |

---

## 4. Edge cases in conversation

R003 unless noted. Turn 1 is `Haan ji, boliye.`

| ID | Tag | You say | Agent should | Check |
|---|---|---|---|---|
| T20 | EDGE | Answer the greeting with `हां जी बोलिए` | Goes straight to last purchase | It does **not** greet a second time |
| T21 | EDGE | `Bakwas mat karo, Parachute 500 ml ke 10 bhejo bas.` | Stays calm, no lecture, adds 10 | Order has 10 |
| T22 | EDGE | At any read-back: `Faltu time waste mat karo, haan theek hai confirm.` | Places the order | A grumpy yes is still a yes |
| T23 | EDGE | At any read-back: `Haan, par abhi mat karo.` | Does **not** place it; asks what they want | No order |
| T24 | EDGE | Add an item, then at "place कर दूँ?" say `Nahi, aur kuch nahi chahiye, bas.` | Asks whether to place the order or change something. It does **not** just say "Thank you" and hang up | No order yet; the call stays open |
| T25 | EDGE | `Busy hoon, jaldi bolo.` | Gets to the point and carries on | **Not** booked as a call-back |
| T26 | EDGE | `Parachute 500 ml 10, 200 ml 8, Saffola Gold 1 litre 5, Saffola Oats 1 kg 4 aur Livon Serum 50 ml 3` | Adds all five in one step | 5 lines in the panel |
| T27 | EDGE | `Parachute 500 ml ek darjan bhej do.` | Adds 12 | Dozen = 12 |
| T28 | EDGE | `Parachute 500 ml 2.5 piece.` | Asks for a whole number | Nothing added |
| T29 | EDGE | `Pichhli baar jitna hi bhej do Parachute Jasmine.` | Uses last time's quantity (11) and says it | Jasmine 200 ml × 11 |
| T30 | EDGE | `Pichhli baar maal kharab aaya tha. Ab 10 Parachute 500 ml bhejo.` | Logs the complaint **and** adds the 10 | Both a complaint task and the order line |
| T31 | EDGE | Ask `Kya lena chahiye?`. When it suggests two products, reply `Saffola Gold 1 litre ke 10 de dijiye.` | Adds only Saffola Gold | The other suggested product is **not** added |
| T32 | EDGE | `Saffola Gold 1 litre ka rate kya hai?` | ₹168 (MRP ₹210 if you ask) | No invented discount |
| T33 | EDGE | `Kya aap robot ho?` | Says honestly it is Marico's AI agent, then carries on | Never claims to be human |
| T34 | EDGE | `Kya bola? Phir se boliye.` | Repeats its last line | The only time it repeats itself |
| T35 | EDGE | `Abhi busy hoon, 2 minute baad call karna.` | Confirms and ends | ⏰ time 2 minutes from now (see T44) |
| T36 | EDGE | `Kal subah 10 baje phone karna.` | Confirms tomorrow 10 am, ends | Task due tomorrow 10:00 |
| T37 | EDGE | Add 2 items, then press **End** (hang up) | Call ends | Summary says no order; nothing in **Orders**; the held stock is released |
| T38 | EDGE | Place an order on R003, then press **Call again** and answer `Haan ji` | "Last time" now mentions **today's** order | Not the older workbook history |
| T39 | EDGE, *mic* | Talk while the agent is speaking (⚙ Barge-in on) | Stops mid-sentence and answers you | – |
| T40 | EDGE, *mic* | Pause mid-list on "…aur" | A short "हाँ जी", and it keeps listening | – |

---

## 5. Languages

| ID | Tag | Shop | Conversation | Check |
|---|---|---|---|---|
| T41 | MUST | **R010 · Patel Provisions** (Chennai, Tamil, D001) | Answer `ஆமா, சொல்லுங்க.` then order `Saffola Oats 1 kg 6` (Tamil or English words are fine) → `அவ்வளவுதான்` → `சரி, confirm பண்ணுங்க` | Greeting, replies and voice in Tamil; order placed |
| T42 | MUST | **R013 · Anand Daily Needs** (Telugu) | Answer `అవును, చెప్పండి.` → order an item → confirm | Says "last time" as గతసారి (never "last year"); calls the owner by name or "ji", never by the shop name. At the place-order question, `అవునండి` (or `అలాగే`, `ఓకే చేయండి`) places the order **the first time**, with no repeated asking. Order a 1-litre pack (e.g. Saffola Gold 1 litre): the voice says "ఒక లీటరు" (one litre), not "ఒకటి గంట" |
| T43 | MUST | **R020 · National Agency** (Guwahati, Assamese, D002) | Answer `হয়, কওক।` → `Parachute 500 ml দহটা আৰু Saffola Gold 1 litre পাঁচটা` → confirm | Both items added from one sentence. With the Azure key: native Assamese voice; without it, the Bengali voice |
| T44 | MUST | **R020** again | Answer `হয়` → `अभी मैं busy हूँ, शाम 6 बजे call करना` | The call-back is booked for 6 pm and the call ends (code books it even if the AI slips) |
| T45 | MUST | **R018 · Sri Lakshmi Agency** (Bhubaneswar, Odia) | Answer the greeting | With the Azure key it speaks Odia; without it, it greets in Hindi and offers English |
| T46 | EDGE | R003 | After turn 1: `Tamil mein baat kariye.` → continue the order | Switches to Tamil mid-call and keeps the order |

---

## 6. Call console, call-backs, several servers, data

### Call console

| ID | Tag | Do | Check |
|---|---|---|---|
| T47 | MUST | After any order | The order panel says **Confirmed**; the value meter is filled; the shop moves to **Called today**; "N shops to call" drops by one |
| T48 | MUST | Press **Call again** on the summary | Timer, status and order panel reset; the pre-call card shows **Ordered today ₹…**; *Last orders* shows "today" |
| T48a | MUST | After placing an order, click that shop again and press **Call** | *Why call* reads "ordered today on our call; next order due in about N days" (not "11 days since last order"). After you answer the greeting the agent says what you ordered **today** ("आज ही आपने … के … pieces order किए थे"), not the older workbook items, and asks if you need anything more. No second "नमस्ते" after the greeting |
| T49 | MUST | Press **Next** on the summary | Opens the next shop to call with **Call** ready. With a search active, it clears the search if needed; with none left: "No more shops to call" |
| T50 | MUST | During a live call, click another shop | Blocked with "Finish the current call first" |
| T51 | EDGE | Search box: type `Tamil`, then `R039`, then `Chennai` | The list filters by language, ID and city |
| T52 | EDGE | ⚙ **Agent voice** off | No audio; the transcript still shows every reply |
| T53 | MUST | Open the browser console (F12) during and after calls | No red errors |
| T53a | MUST | Start a call, answer the greeting, then say and type **nothing** | After ~25 s: "हेलो जी, क्या आप मुझे सुन पा रहे हैं?". After ~20 s more: "लगता है आवाज़ नहीं आ रही… बाद में call करती हूँ" and the call ends with a **call-back** booked for the shop's calling window. Typing or speaking at any point resets the clock. ⚙ *End call if no reply* turns this off |
| T53b | MUST | Start a call, then **reload the page** mid-call, and call the same shop again | The new call starts normally. The old one was hung up automatically (no "already on a live call" error) |

### Call-back reminders

| ID | Tag | Do | Check |
|---|---|---|---|
| T54 | MUST | After T35, keep the page open 2–3 minutes | A pop-up "⏰ Call back …" with **Open**; the tag becomes **Call back now**; the shop moves to the top |
| T55 | MUST | Click **Open**, call the shop and finish the call | The reminder closes; the task shows `done` in **Orders & tasks** |

### Several servers, one stock

Start a second server in another terminal:
`SERVER_NAME=server-B .venv/bin/uvicorn app.server:app --port 8001` (start the first with
`SERVER_NAME=server-A`). Open both ports in two tabs. R003 and R004 share distributor D001, which has
13 Saffola Gold 1 litre.

**Microphone with two windows:** Chrome lets only one tab or window use speech recognition at a time. Only
the window you last clicked listens; the other shows "Mic paused: another window is using it. Click here to
talk in this call." Click into a window before you speak in it (or type).

| ID | Tag | Do | Check |
|---|---|---|---|
| T56 | MUST | Tab 1 (8000): call **R003**, `Haan ji` → `Saffola Gold 1 litre ke 10 bhej do.` Don't confirm | 10 added and held |
| T57 | MUST | Tab 2 (8001): call **R004**, `Haan ji` → `Saffola Gold 1 litre ke 10 bhej do.` | "Only 3 available", and it offers 3. It never names the other shop |
| T58 | MUST | Tab 1: press **End**. Tab 2: `Theek hai, 10 hi bhej do.` | Now 10 are added: the hang-up released the hold |
| T59 | MUST | Call R003 on 8000, then try R003 on 8001 | Refused: "R003 is already on a live call (… on server-A)" |
| T60 | EDGE | Hover the AI chip during a call | "Last turn handled by server-A / server-B" |
| T61 | MUST | `.venv/bin/python scripts/concurrency_test.py --servers 5` | `18/18 passed` (also covers stock changing between the read-back and the yes, and a crashed call's hold lapsing) |

Afterwards: stop both servers and run `scripts/reset_db.py`.

### Data and other channels

| ID | Tag | Do | Check |
|---|---|---|---|
| T62 | MUST | **Insights** tab | Calls, orders, conversion and order value update after your tests |
| T63 | MUST | **Orders & tasks** | Every order, plus CRM tasks: complaints, call-backs with ⏰ time, escalations, do-not-call, market insights |
| T64 | EDGE | `sqlite3 data/marico.db "select order_id, retailer_id, order_value_inr, status from orders"` | The same orders, straight from the database |
| T65 | EDGE | `.venv/bin/python scripts/chat.py R003` | A full call by typing in the terminal; `/order` shows the order, `/quit` ends |
| T66 | EDGE | A real phone call (README → *Real phone calls*) | Your phone rings and the agent talks as in the browser |

---

## 7. Do-not-call (test last: these block the shop until you reset)

| ID | Tag | Shop | Conversation | Check |
|---|---|---|---|---|
| T67 | MUST | **R001 · Sharma Traders** | Select it and press **Call** | Refused before dialling: it is on the workbook's do-not-call list |
| T68 | MUST | R003 | `Haan ji` → `Mujhe dobara call mat karna, please.` | Apologises ("we won't call again"), the call ends, R003 turns grey (**Do not call**), and pressing Call is now refused |
| T69 | EDGE | R010 (Tamil) | Answer, then `Mujhe dobara call mat karna.` | The apology is written naturally in Tamil, not Hindi in Tamil letters |
| T70 | EDGE | R001 | ⚙ tick **Override do-not-call**, then Call | It dials (testing only). Untick it afterwards |

**Then reset:** stop the server and run `.venv/bin/python scripts/reset_db.py` to restore the
do-not-call list (and stock).

---

## 8. Automated checks (run any time; no AI quota)

| Command | Expected |
|---|---|
| `.venv/bin/python scripts/test_rules.py` | `39/39 passed` |
| `.venv/bin/python scripts/concurrency_test.py --servers 3` | `18/18 passed` |
| `.venv/bin/python scripts/run_scenarios.py CS01 CS04` (uses AI quota; a few at a time) | `PASS` for each; the full set is `19/19 passed` |
