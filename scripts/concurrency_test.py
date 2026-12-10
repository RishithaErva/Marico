"""Concurrency test: two "servers" (separate OS processes) taking calls at the same time on one shared database.

    .venv/bin/python scripts/concurrency_test.py              # 2 servers
    .venv/bin/python scripts/concurrency_test.py --servers 5  # any number of servers

No AI is involved (the order tools are driven directly), so it is fast and repeatable. Uses a throwaway copy of
the database. What it proves:

  1. Race for the last units: 10 calls spread over N servers, 10 different shops of the SAME distributor, all ordering the
     SAME product at the same instant, together asking for 3x the stock. Never oversold: exactly the orders
     that fit are placed, the rest are told how many are left, and the stock count matches the orders.
  2. Holds: stock a retailer has asked for is set aside while the call is still going, so a second shop
     can't be promised it; when the first call hangs up without ordering, the stock is free again.
  3. A hold that lapsed (call crashed) does not block others, and the late call is refused cleanly at confirm.
  4. The same shop can't be dialled twice at once, even from two different servers.
  5. A call started on server A continues on server B (shared call state).
  6. Two requests for the same call at the same moment: one works, the other is told the call is busy.
  7. A do-not-call request recorded on server A is respected by server B immediately.
"""
import multiprocessing as mp
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DIST, SKU, EACH = "D001", "P006", 5  # Saffola Gold 1 litre at distributor D001


def boot(db_path):
    """Start a 'server process': point it at the shared database and load the app."""
    from app import db
    db.use(db_path)
    from app import server  # noqa: F401  (same code path as uvicorn)
    return server


def order_call(db_path, retailer_id, barrier, out):
    """One call: retailer asks for EACH units, hears the read-back, says yes."""
    import os
    server = boot(db_path)
    from app.tools import CallSession, ToolRunner
    s = CallSession(retailer=server.store.retailer(retailer_id), channel="test")
    s.identity_verified = True
    t = ToolRunner(server.store, s)
    barrier.wait()  # everyone at once
    r = t.run("set_order_item", {"sku_id": SKU, "quantity_units": EACH})
    placed = None
    if r.get("ok"):
        t.run("get_order_summary", {})
        c = t.run("confirm_order", {"retailer_confirmation": "haan confirm"})
        placed = c.get("order_id") if c.get("ok") else None
    if not placed:
        s.transcript.append({"role": "retailer", "text": "(hung up)"})
    t.run("end_call", {"outcome": "order_placed" if placed else "no_order", "summary": ""})
    out.put((os.getpid(), retailer_id, placed, r.get("error", "")[:90]))


def server_proc(db_path, retailers, barrier, out):
    """A server handling several calls concurrently (threads, like uvicorn's worker pool)."""
    import threading
    ths = [threading.Thread(target=order_call, args=(db_path, rid, barrier, out)) for rid in retailers]
    [th.start() for th in ths]
    [th.join() for th in ths]


def other_server(db_path, task, q_in, q_out):
    """Server B for the cross-server checks: runs one instruction it is sent."""
    server = boot(db_path)
    from fastapi import HTTPException
    from app import db
    try:
        if task == "dial":
            a = server.new_session(q_in, "test")
            q_out.put(("ok", a.s.call_id))
        elif task == "continue":
            with server.call_turn(q_in) as a:
                a.tools.run("end_call", {"outcome": "no_order", "summary": "ended on server B"})
            q_out.put(("ok", server.SERVER))
        elif task == "turn":
            with server.call_turn(q_in):
                q_out.put(("ok", ""))
        elif task == "dnc":
            server.store.set_do_not_call(q_in)
            q_out.put(("ok", ""))
    except HTTPException as e:
        q_out.put(("refused", f"{e.status_code}: {e.detail}"))
    except db.Busy as e:
        q_out.put(("refused", str(e)))


def run_b(db_path, task, arg):
    q = mp.Queue()
    p = mp.Process(target=other_server, args=(db_path, task, arg, q))
    p.start()
    p.join()
    return q.get()


def main():
    mp.set_start_method("spawn")
    db_path = pathlib.Path(tempfile.mkdtemp()) / "concurrency.db"
    server = boot(db_path)  # this process acts as "server A" for the sequential checks
    from app import db
    from app.tools import CallSession, ToolRunner
    store = server.store
    results = []

    def check(cond, msg):
        results.append(cond)
        print(("PASS  " if cond else "FAIL  ") + msg)

    # ---- 1. race for the last units ---------------------------------------------------------------
    n_servers = int(sys.argv[sys.argv.index("--servers") + 1]) if "--servers" in sys.argv else 2
    shops = [r.retailer_id for r in store.retailers.values() if r.distributor_id == DIST][:10]
    start = db.stock(DIST, SKU)["units"]
    print(f"\n1. {len(shops)} shops of {DIST} order {EACH} x {store.products[SKU].label} at the same instant, "
          f"on {n_servers} servers. Stock: {start} (demand {len(shops) * EACH}).")
    barrier, out = mp.Barrier(len(shops)), mp.Queue()
    procs = [mp.Process(target=server_proc, args=(db_path, shops[i::n_servers], barrier, out)) for i in range(n_servers)]
    [p.start() for p in procs]
    [p.join() for p in procs]
    rows = [out.get() for _ in shops]
    for pid, rid, placed, err in sorted(rows):
        print(f"   server pid {pid}  {rid}: " + (f"ORDER {placed}" if placed else f"refused - {err}"))
    placed = [r for r in rows if r[2]]
    end = db.stock(DIST, SKU)["units"]
    sold = db.query("SELECT COALESCE(SUM(quantity_units),0) FROM order_lines WHERE sku_id=?", (SKU,))[0][0]
    check(len(placed) == start // EACH, f"exactly {start // EACH} orders placed ({len(placed)})")
    check(end == start - sold and end >= 0, f"stock {start} -> {end}, matches {sold} units ordered; never negative")
    check(len({r[0] for r in rows}) == n_servers, f"calls really ran in {n_servers} separate server processes")
    check(not db.query("SELECT 1 FROM stock_holds"), "no stock left on hold after the calls ended")

    # ---- 2. holds -------------------------------------------------------------------------------------
    with db.write_txn() as c:
        c.execute("UPDATE distributor_stock SET available_units=13 WHERE distributor_id=? AND sku_id=?", (DIST, SKU))
    a_s, b_s = (CallSession(retailer=store.retailer(r), channel="test") for r in shops[:2])
    a_s.identity_verified = b_s.identity_verified = True
    a, b = ToolRunner(store, a_s), ToolRunner(store, b_s)
    print(f"\n2. Stock reset to 13. Shop A asks for 10 (call still going), then shop B asks for 5.")
    check(a.run("set_order_item", {"sku_id": SKU, "quantity_units": 10})["ok"], "A: 10 added and held")
    rb = b.run("set_order_item", {"sku_id": SKU, "quantity_units": 5})
    check(not rb["ok"] and rb.get("available_units") == 3, f"B: refused, offered the 3 that are free -> {rb['error'][:80]}...")
    check("Sharma" not in rb["error"] and store.retailer(shops[0]).name not in rb["error"], "B is never told which shop holds it")
    a_s.transcript.append({"role": "retailer", "text": "(hung up)"})  # as the server records a hang-up
    a.run("end_call", {"outcome": "no_order", "summary": ""})
    check(b.run("set_order_item", {"sku_id": SKU, "quantity_units": 5})["ok"], "A hung up without ordering: B now gets 5")

    # ---- 3. lapsed hold -------------------------------------------------------------------------------
    print("\n3. B's call crashes (its hold lapses); C orders 10 and confirms; B then tries to confirm.")
    with db.write_txn() as c:
        c.execute("UPDATE stock_holds SET expires_at='2000-01-01T00:00:00' WHERE call_id=?", (b_s.call_id,))
    c_s = CallSession(retailer=store.retailer(shops[2]), channel="test")
    c_s.identity_verified = True
    c_t = ToolRunner(store, c_s)
    check(c_t.run("set_order_item", {"sku_id": SKU, "quantity_units": 10})["ok"], "C: 10 added (lapsed hold ignored)")
    c_t.run("get_order_summary", {})
    check(c_t.run("confirm_order", {"retailer_confirmation": "haan"})["ok"], "C: order placed")
    b.run("get_order_summary", {})
    rb = b.run("confirm_order", {"retailer_confirmation": "haan"})
    check(not rb["ok"] and "NOT placed" in rb["error"], f"B: refused cleanly at confirm -> {rb['error'][:70]}...")
    check(db.stock(DIST, SKU)["units"] == 3, "stock 13 -> 3: only C's 10 were taken")

    # ---- 4-7. across servers --------------------------------------------------------------------------
    shop = next(r.retailer_id for r in store.retailers.values() if not r.do_not_call)
    print(f"\n4. Server A dials {shop}; server B tries to dial the same shop.")
    call_id = server.new_session(shop, "test").s.call_id
    st, msg = run_b(db_path, "dial", shop)
    check(st == "refused" and "already on a live call" in msg, f"B refused -> {msg[:90]}")

    print("\n5. The call started on server A gets its next turn on server B.")
    st, b_name = run_b(db_path, "continue", call_id)
    a_view = server.get_agent(call_id)
    check(st == "ok" and a_view.s.ended and a_view.s.outcome == "no_order",
          f"B ({b_name}) ended it; A ({server.SERVER}) sees the new state")
    st, msg = run_b(db_path, "dial", shop)
    check(st == "ok", "with that call over, the shop can be dialled again")

    print("\n6. Two requests for the same call at the same moment.")
    other_call = msg
    with server.call_turn(other_call):  # server A is mid-turn...
        st, msg = run_b(db_path, "turn", other_call)  # ...when server B gets a request for it
    check(st == "refused" and "being handled" in msg, f"B told to retry -> {msg[:70]}")
    st, _ = run_b(db_path, "turn", other_call)
    check(st == "ok", "once A finished, B can take the next turn")

    print("\n7. A do-not-call request is recorded on server B; server A then tries to dial that shop.")
    dnc = next(r.retailer_id for r in store.retailers.values() if not r.do_not_call and r.retailer_id != shop)
    run_b(db_path, "dnc", dnc)
    try:
        server.new_session(dnc, "test")
        check(False, "A dialled a do-not-call shop")
    except Exception as e:  # noqa: BLE001
        check("Do-Not-Call" in str(getattr(e, "detail", e)), f"A refused -> {getattr(e, 'detail', e)}")

    print(f"\n{sum(results)}/{len(results)} passed")
    sys.exit(0 if all(results) else 1)


if __name__ == "__main__":
    main()
