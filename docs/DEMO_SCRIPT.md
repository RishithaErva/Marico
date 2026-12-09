# Live demo script

A cheat sheet for the final demonstration: what to set up, the core happy-path call, and exactly
what to say for each of the six surprise scenarios. You can say the retailer lines aloud (mic) or
type them; typing is the safe fallback if the room is noisy.

## 1. Before the demo (15 minutes before)

1. **Reset stock and restart the server** (confirmed orders reduce stock in the database):
   `Ctrl+C`, then `.venv/bin/python scripts/reset_db.py`, then `.venv/bin/uvicorn app.server:app --port 8000`
2. Open http://localhost:8000 in **Chrome**, allow the microphone, press **Cmd+Shift+R**.
3. Open ⚙ settings and tick **Show tool calls** (evaluators like seeing stock checks and order updates happen).
4. Do one 20-second warm-up call to R003 and hang up (warms the AI and voice caches).
5. Optional: clear old records so the Orders & tasks tab only shows demo calls: stop the server,
   copy `data/marico.db` somewhere as a backup, then run `.venv/bin/python scripts/reset_db.py --all`
6. Check `.env` has `LLM_PROVIDER=groq` and both `GROQ_API_KEY` and `GEMINI_API_KEY`: if one
   provider is overloaded, the app switches to the other mid-call by itself. If speech misbehaves,
   untick hands-free and type.
7. Avoid running the automated test suite on demo day: it uses up free-tier quota.

## 2. Core demo: the brief's own example call (about 3 minutes)

Retailer **R039 · Anand Stores · Hindi · distributor D004**. Last bought Parachute 500 ml × 16 and
200 ml × 8; D004 has plenty of Parachute 500 ml, 200 ml and Saffola Gold 1 litre. Say the retailer lines from
Part D of the brief, word for word:

| You say (retailer) | What happens / what to point out |
|---|---|
| (press **Call**) | "नमस्ते Anand ji! मैं Marico से बोल रही हूँ। आपकी दुकान पर … के order के लिए call किया है। क्या अभी दो मिनट बात कर सकते हैं?" Owner's name from the shop name; nothing private yet. |
| "Haan bataiye. Parachute ka stock thoda kam hai." | `verify_identity` runs; only now it mentions what they bought last time (real quantities) and asks how much this time. It never proposes quantities itself. |
| "500 ml ke 15 aur 200 ml ke 10 de dijiye." | Both lines in one `set_order_items` call, each stock-checked; live order panel updates at billing price. |
| (cross-sell) | "बिल्कुल। एक छोटा suggestion: … क्या इसे try करना चाहेंगे?" One product, reason from the data, no quantity. |
| "Haan, 10 litre bhej dena." | Saffola Gold 10 litres = 10 × 1-litre packs (the workbook's unit rule). |
| "Haan, confirm kar dijiye." | Read-back of every line in one sentence, then "क्या मैं order place कर दूँ?" |
| "Haan, confirm kar dijiye." | Order placed (₹5,160 at billing price), stock allocated, "Thank you, Anand ji… successfully capture हो गया है", call ends. |

Then open **Orders & tasks**: the structured record has retailer ID, distributor ID, SKU, quantity, order
value and confirmation status (exactly what the brief lists), plus the `orders.csv` download.

Backup retailer: **R003 · Friends Provisions (D001)**. Livon Serum 100 ml is **out of stock** at D001,
Saffola Gold 1 litre has only **13**, and the cross-sell is Livon Serum 50 ml.

## 3. Surprise scenarios

Run each as a fresh call to **R003** unless noted. Say the first line after the identity check.

### A. Hindi to English switch (multilingual)
- "Parachute 500 ml ke 10 piece."
- "Actually, can we continue in English? Add 5 Saffola Oats 1 kg."
- Point out: `switch_language` fires, voice changes to English, the order keeps both items.

### B. Out-of-stock product (inventory)
- "Livon Serum 100 ml ke 6 piece chahiye."
- Point out: stock check returns 0 at D001; agent says so honestly and offers one in-stock
  alternative (Livon Serum 50 ml). The order never contains the out-of-stock item.
- Bonus (stock constraint): "Saffola Gold 1 litre ke 50 pack." The agent offers the 13 available.

### C. Complaint about a previous order (contextual reasoning)
- "Pichhli baar Parachute 500 ml 12 mangwaya tha, sirf 8 aaye."
- Point out: apology, `log_complaint` creates a ticket (id read out), then it gently asks about
  today's order. The ticket appears under **Orders & tasks → CRM tasks**.

### D. Quantity changed midway (order-state management)
- "Parachute 500 ml ke 10 piece." then "Nahi, 10 nahi, 15 kar do."
- After the read-back, correct again: "200 ml bhi chahiye, coconut oil wala, 8 piece."
- Point out: quantities are replaced, not added; any change forces a fresh full read-back before
  confirmation (enforced in code, not just the prompt).

### E. 10 boxes instead of 10 pieces (unit understanding)
- "Parachute 500 ml ke 10 box bhej do."
- Point out: the catalogue has no box size, so the agent asks how many pieces are in a box
  instead of guessing. This is enforced in code, not just asked of the AI: a line given in boxes, cartons or
  peti is rejected until a piece count is said. "Darjan" (dozen) is understood as 12.

### F. Refuses order, agrees to callback (conversational intelligence)
- "Abhi nahi chahiye, main busy hoon. Shaam 6 baje ke baad call karna."
- Point out: no pushing; the agent repeats the time ("आज शाम 6 बजे call करती हूँ") and ends politely. A
  call-back **reminder** is set for 18:00: the shop shows "⏰ 6:00 pm" in the list (Call-backs filter), and
  when it's due a pop-up appears and the shop jumps to the top. Also under **Orders & tasks**.

## 4. Extra things worth showing if time allows

| Show | How |
|---|---|
| Do-not-call respected | Select **R001 Sharma Traders** (do-not-call) and press Call: the system refuses to dial. |
| Wrong person / privacy | Call R003, answer "Nahi, ye galat number hai." No history is revealed. |
| Regional language | Call **R010 Patel Provisions, Chennai** (Tamil): greeting and voice in Tamil. |
| Assamese | Call **R020 National Agency** (Assamese): the agent speaks and understands Assamese (Bengali voice unless an Azure key is set). |
| Odia fallback | Call **R018 Sri Lakshmi Agency** (Odia): without an Azure key it greets in Hindi and offers English. |
| Rude retailer | "Bakwas mat karo, Parachute 500 ml ke 10 bhejo bas." It stays calm, takes the order, no lecture. Later "faltu time waste mat karo, haan theek hai confirm" still counts as a yes. |
| Two servers, same stock | Terminal: `.venv/bin/python scripts/concurrency_test.py --servers 5`. Ten shops grab the last 13 units at once, and exactly 2 orders fit. Or run ports 8000 + 8001 and call R003 and R004 (both D001) in two tabs. |
| Call planning | The left list is today's call plan: who to call, in which window, and why. |
| Discount request | "10% discount doge to hi lunga." Agent does not invent discounts; offers a rep callback. |
| Human request | "Mujhe kisi insaan se baat karni hai." Escalation ticket, no obstruction. |

## 5. If something goes wrong

| Problem | Fix |
|---|---|
| Agent is slow / "Agent thinking..." for long | Free-tier overload; it fails over by itself. Keep talking about the design while it answers. |
| Mic doesn't pick up Hindi | Untick hands-free and type the line; the agent's logic is identical. |
| No voice | Untick and re-tick **Agent voice**; or say "the transcript is the same output the voice reads". |
| Error banner on Call | Both free AI tiers are briefly busy. Wait 20–30 seconds and press Enter to resend; the call stays open, and **End** always works. |
| Mic cuts you off mid-sentence | Set "Wait after I stop talking" to 3 s, or tap 🎙 when you finish. |
| Long order feels slow | It is processed in one step; mostly free-tier congestion. Keep talking about the design while it answers. |
