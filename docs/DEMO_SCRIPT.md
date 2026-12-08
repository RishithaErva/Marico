# Live demo script

A cheat sheet for the final demonstration: what to set up, the core happy-path call, and exactly
what to say for each of the six surprise scenarios. You can say the retailer lines aloud (mic) or
type them; typing is the safe fallback if the room is noisy.

## 1. Before the demo (15 minutes before)

1. **Restart the server** so stock and memory are fresh (confirmed orders reduce stock while it runs):
   `Ctrl+C`, then `.venv/bin/uvicorn app.server:app --port 8000`
2. Open http://localhost:8000 in **Chrome**, allow the microphone, press **Cmd+Shift+R**.
3. Tick **Show tool calls** (evaluators like seeing stock checks and order updates happen).
4. Do one 20-second warm-up call to R003 and hang up (warms the AI and voice caches).
5. Optional: clear old records so the Orders & tasks tab only shows demo calls:
   `mkdir -p outputs/old && mv outputs/*.jsonl outputs/*.csv outputs/old/ 2>/dev/null`
6. Check `.env` has `LLM_PROVIDER=groq` and both `GROQ_API_KEY` and `GEMINI_API_KEY`: if one
   provider is overloaded, the app switches to the other mid-call by itself. If speech misbehaves,
   untick hands-free and type.
7. Avoid running the automated test suite on demo day: it uses up free-tier quota.

## 2. Core demo (about 3 minutes)

Retailer **R003 · Friends Provisions, Delhi · Hindi · distributor D001**.
Useful facts: last bought Parachute 500 ml × 6; Livon Serum 100 ml is **out of stock** at D001;
Saffola Gold 1 litre has only **13** in stock; the cross-sell is **Livon Serum 50 ml**.

| You say (retailer) | What to point out |
|---|---|
| (press **Call**) | Agent introduces itself as an AI assistant and confirms the shop. Nothing private yet. |
| "Haan ji, main hi bol raha hoon." | `verify_identity` runs; only now does it mention purchase history and suggest quantities. |
| "Parachute 500 ml ke 12 piece bhej do." | `set_order_item` with a stock check; live order panel updates with billing price. |
| "Bas itna hi." | One cross-sell (Livon Serum 50 ml) with a reason from the data, not a made-up pitch. |
| "Nahi, wo nahi chahiye." | Accepts the no; reads back every line and the total. |
| "Haan, confirm kar do." | Order confirmed, order id shown, stock allocated, call ends. |

Then open **Orders & tasks** and show the structured order record and `orders.csv` download.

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
  instead of guessing. "Darjan" (dozen) is understood as 12.

### F. Refuses order, agrees to callback (conversational intelligence)
- "Abhi nahi chahiye, main busy hoon. Shaam 6 baje ke baad call karna."
- Point out: no pushing; `schedule_callback` task created with the requested time; call ends
  politely. Shown under **Orders & tasks**.

## 4. Extra things worth showing if time allows

| Show | How |
|---|---|
| Do-not-call respected | Select **R001 Sharma Traders** (do-not-call) and press Call: the system refuses to dial. |
| Wrong person / privacy | Call R003, answer "Nahi, ye galat number hai." No history is revealed. |
| Regional language | Call **R010 Patel Provisions, Chennai** (Tamil): greeting and voice in Tamil. |
| Unsupported language fallback | Call **R018 Sri Lakshmi Agency** (Odia): greets in Hindi, offers English. |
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
