# Demo video script

About 6–7 minutes, in one flow:

1. The call console UI
2. **One call** that covers every tricky case and ends with a placed order
3. The Insights screen
4. The Orders & tasks screen
5. The concurrency test

**SAY** is what you speak to the viewer. **DO** is what you click. **RETAILER** is the line you give the
agent as the shopkeeper: speak it into the mic, or type it in the text box and press Enter (typing is
safer). The agent's replies change a little each time, so don't read them out. Let them play, then
continue.

---

## Before you press record

1. Stop the server (`Ctrl+C`) and reset stock: `.venv/bin/python scripts/reset_db.py`
2. Start it again: `.venv/bin/uvicorn app.server:app --port 8000`
3. Open <http://localhost:8000> in Chrome, set zoom to 110–125%, allow the microphone, hard-refresh
   (Cmd+Shift+R).
4. ⚙ settings → tick **Show tool calls**.
5. Make one short warm-up call to any shop **other than R003** and hang up. This warms the AI and voice
   caches.
6. Open a second Terminal window in the project folder for the last part.
7. Turn on Do Not Disturb. Wear headphones so the agent's voice doesn't go back into your mic.
8. Start recording: **Cmd + Shift + 5** → *Record Selected Portion* → Options → your microphone.

The call uses **R003 · Friends Provisions** (Delhi, Hindi, distributor D001). At D001, *Livon Serum 100 ml*
is out of stock and *Saffola Gold 1 litre* has only 13 packs, which is what makes the tricky cases happen.

---

## Part 1 — Introduction and the call console (0:00 – 1:15)

**DO:** Show the whole console, no shop selected.

**SAY:**
> "Hi, this is my prototype for Marico's AI-powered general trade telecalling. It's an AI agent that
> calls kirana stores, talks to the owner in their language, suggests products from what the shop
> actually buys and what the distributor actually has in stock, and turns the conversation into a
> clean, structured order. Let me first walk you through the screen."

**DO:** Point at the header.

**SAY:**
> "At the top there are three screens: the Call console, Insights, and Orders and tasks. This chip
> shows which AI model is answering. If one provider is slow, the agent switches to a backup in the
> middle of the call."

**DO:** Point at the left panel, then click a couple of filter chips (for example *Overdue*, then *All*).

**SAY:**
> "On the left is today's call plan. Every retailer from Marico's data is ranked by who is most due
> for an order, based on how often they buy and when they last ordered. These filters show overdue
> shops, shops likely to be low on stock, call-backs, shops already called today, and do-not-call
> shops. The agent will never dial a do-not-call shop. I can also search by name, city, language or ID."

**DO:** Click **R003 · Friends Provisions**.

**SAY:**
> "When I pick a shop, the middle panel prepares the call. It shows the order value we expect today,
> what they bought last time and how long ago, which products the agent may suggest, and one new
> product to offer. On the right is the retailer card: why we're calling, their preferred calling
> window, and their distributor."

**DO:** Open ⚙ settings briefly, then close it.

**SAY:**
> "In settings, I can talk hands-free through the mic or type, turn the agent's voice on or off, and
> allow barge-in, so the shopkeeper can interrupt the agent like a real person would. I've turned on
> 'Show tool calls', so you can see every stock check and order update as it happens."

---

## Part 2 — One call that shows everything (1:15 – 4:15)

**SAY:**
> "Now I'll make one call and play the shopkeeper. I'll throw in the things that happen on real calls:
> a complaint, boxes instead of pieces, an out-of-stock product, asking for more than is available, a
> language switch and a change of mind."

**DO:** Press **Call Friends Provisions**. Let the greeting play.

**SAY (over the greeting):**
> "Up here is the call's progress: greet, identity, order, cross-sell, read-back and confirmed. The
> agent greets the owner and asks for two minutes. It doesn't reveal any purchase history until it
> knows it's speaking to the right shop."

### 2a. Identity

**RETAILER:** `Haan ji, boliye.`

**SAY:**
> "Identity is confirmed, so now it mentions what they bought last time and asks what they need."

### 2b. Complaint, escalated to a human

**RETAILER:** `Pehle ek problem hai. Pichhli baar jo Parachute 500 ml aaya tha, uski quality kharab thi, bottles leak ho rahi thi. Ye baat aapke sales wale insaan tak pahunchao. Order main abhi de deta hoon.`

**SAY (point at the tool calls and Call events on the right):**
> "The shopkeeper complains about bad quality last time and wants a human to deal with it. The agent
> apologises, logs a complaint ticket, and hands it to a human sales representative, without arguing.
> Both appear here under call events. And because they still want to order, it carries on."

### 2c. Boxes instead of pieces

**RETAILER:** `Parachute 500 ml ke 2 box bhej do.`

**SAY:**
> "I asked for boxes. The data doesn't define how many pieces are in a box, so instead of guessing,
> it asks how many pieces. Nothing is added to the order until I give a piece count. That rule is
> enforced in code, not left to the AI."

**RETAILER:** `24 piece.`

**SAY (point at the Order panel):**
> "Now 24 pieces are added, after a stock check, at the distributor's billing price."

### 2d. Out of stock

**RETAILER:** `Livon Serum 100 ml ke 6 piece bhi chahiye.`

**SAY:**
> "Livon Serum 100 ml is out of stock at this distributor. The agent says so honestly, never adds it,
> and offers one in-stock alternative: the 50 ml pack."

**RETAILER:** `Theek hai, 50 ml wala 6 de do.`

### 2e. More than available

**RETAILER:** `Saffola Gold 1 litre ke 20 pack chahiye.`

**SAY:**
> "I asked for 20, but the distributor has only 13. It offers the 13 that exist and never promises
> stock it doesn't have. While the call is open, the stock in my order is held for this shop, so no
> other call can sell it at the same time."

**RETAILER:** `Theek hai, 13 hi bhej do.`

### 2f. Language switch

**RETAILER:** `Can we continue in English? And add 5 Saffola Oats 1 kg.`

**SAY:**
> "I've switched to English in the middle of the call. The agent changes its language and voice, and
> keeps everything already in the order. It works the same way in eleven Indian languages, each with
> its own voice, and every reply is checked to make sure it's in the right script."

### 2g. Change of mind

**RETAILER:** `Actually, make the Parachute 30 pieces instead of 24.`

**SAY:**
> "I changed a quantity. The order now shows 30, a replacement, not 24 plus 30."

### 2h. Suggestion, read-back and confirm

**DO:** If the agent suggests a product, answer:

**RETAILER:** `No, that's all for today.`

**SAY:**
> "It made one suggestion, based on this shop's own buying pattern, and accepted my no without pushing.
> Before placing anything, it reads back the complete order and asks for a clear yes."

**RETAILER:** `Yes, place the order.`

**SAY (point at the summary card, the Order panel and the flow bar):**
> "The order is placed. Stock is now allocated, the call ends by itself, and we get a summary. In one
> call it handled a complaint and an escalation, boxes, an out-of-stock item, a stock limit, a language
> switch and a change of mind, and still ended with a correct order. In the call plan, the shop is now
> marked as ordered."

> If the agent ever goes off track, don't stop. Type the next line and carry on, or re-record just this
> part.

---

## Part 3 — Insights (4:15 – 5:00)

**DO:** Click the **Insights** tab.

**SAY:**
> "This is the Insights screen, for the sales manager."

**DO:** Point at the big number at the top.

**SAY:**
> "At the top is the order value waiting in today's call plan: how much business is still to be
> captured from retailers who are due a call, and how many shops are on do-not-call. Next to it are
> calls made, orders, conversion rate, value captured, average order value, and how often a
> suggested product was accepted."

**DO:** Move the mouse over the charts (hovering shows the exact values).

**SAY:**
> "Below that, the charts show today's call plan by language, so we know how many calls are needed in
> each language; call outcomes; revenue by brand; the top products ordered; distributor stock health,
> with green available, amber low and red out of stock; and the follow-ups the agent created:
> complaints, escalations, call-backs and market insights. Every number comes straight from SQL queries
> on the database."

---

## Part 4 — Orders & tasks (5:00 – 5:45)

**DO:** Click the **Orders & tasks** tab.

**SAY:**
> "This is the Orders and tasks screen. The top row shows totals: calls, orders, conversion, order
> value, average order, suggestions accepted and open tasks. This line shows where everything is
> stored, the database and its tables."

**DO:** Point at the order you just placed in **Confirmed orders · OMS feed**.

**SAY:**
> "Here is the order from that call. It's one structured record with the order ID, retailer ID,
> distributor ID, each product with its SKU and quantity, the order value at billing price, the status
> CONFIRMED, and the language of the call. These are exactly the fields the brief asks for. It can be
> downloaded as a CSV, and in production the same record goes straight into the order management
> system."

**DO:** Click **Download orders.csv** briefly, then scroll to **CRM tasks**.

**SAY:**
> "Below are the CRM tasks the agent created. Here's the quality complaint from the call, assigned to
> the distributor's service desk, and the escalation assigned to the area sales representative. Call-
> backs show up here with their time, along with do-not-call requests and market insights."

**DO:** Scroll to **Call log**.

**SAY:**
> "And the call log keeps every call: when it happened, the outcome, the order it produced, the final
> language and a short summary."

---

## Part 5 — Concurrency: many servers, one stock (5:45 – 6:45)

**DO:** Switch to the second Terminal window and run:

```bash
.venv/bin/python scripts/concurrency_test.py --servers 5
```

**SAY (while it runs):**
> "Finally, scale. To reach five lakh retailers a day, many servers have to take calls at the same
> time, and they must never sell the same stock twice.
> This test starts five separate server processes on one shared database. Ten shops of the same
> distributor all order Saffola Gold at the exact same instant. Together they ask for fifty units,
> but only thirteen are in stock."

**DO:** Point at the first block of results.

**SAY:**
> "Exactly two orders go through, ten units in total. Every other shop is told honestly that only
> three are left. Stock goes from thirteen to three and never goes negative. Nothing is oversold, even
> though the calls ran on five different servers."

**DO:** Scroll down to the rest of the PASS lines and the final `18/18 passed`.

**SAY:**
> "The test also checks the other things a large deployment needs:
> stock is held while a call is still going, and released if the retailer hangs up;
> a call that crashes doesn't block anyone else;
> the same shop can't be dialled twice from two servers;
> a call that starts on one server can continue on another;
> and a do-not-call request recorded on one server is respected by all of them immediately.
> All eighteen checks pass. Because the call servers are stateless, scaling up just means adding more
> of them."

---

## Part 6 — Close (6:45 – 7:00)

**SAY:**
> "So that's the prototype: one agent that handles real-world calls in many languages, works from live
> stock, produces clean orders and CRM tasks, and scales safely across servers. Today it runs in a
> browser call console. Connecting real phone lines through an Indian telephony provider is the next
> step, and the plan to grow from a 2,000-shop pilot to five lakh retailers is in the Scalability
> deck. Thank you."

**DO:** Stop recording (the stop button in the menu bar, or **Cmd + Ctrl + Esc**).

---

## If something goes wrong while recording

| Problem | What to do |
|---|---|
| The agent takes a long time to answer | Keep talking ("it's on the free AI tier, so it can take a moment"), or trim the wait later |
| The mic mishears you | Type the line instead; the result is the same |
| The agent's wording differs from what you expected | That's fine, the replies vary. Carry on with the next line |
| The agent ends the call after the escalation | Press **Call again** and continue from 2c (boxes). Or re-record Part 2 |
| The agent adds the alternative or the 13 packs before you answer | Just say the next line; the order panel will show the right result |
| A part goes badly | Stop, reset stock (`scripts/reset_db.py`), restart the server and record that part again. Join the clips in iMovie |
| Stock runs out after several takes | Reset stock as in "Before you press record" |
