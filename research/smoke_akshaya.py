"""Offline smoke test of programs/akshaya_nidhi.py's running loop (not its strategy: see replay_akshaya.py).

    MERIDIAN_DATA=<root> python -m research.smoke_akshaya [paper|paper-quotes|live-fake]

Runs the program's App.run() in a temporary folder on a fast simulated clock (one real second = 10 market
minutes) over several sessions, with:
* a fake NSE that serves real bhavcopy rows from <root>/hf/equity/bhav.parquet, each session "published" at
  18:00 on its day (nothing is downloaded);
* paper        : no Angel credentials (paper fills wait for the next bhavcopy, at the open);
* paper-quotes : a fake Angel session giving quotes from the same rows (fills at the quoted open);
* live-fake    : the live code path against a fake Angel API (orders, order book, holdings, funds). Nothing
  leaves the machine.
Checks the status file, the trades CSV, the state file, queue handling and the SIGINT exit, and prints a summary.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from research import equity as E

PROGRAM = os.path.join(os.path.dirname(__file__), "..", "programs", "akshaya_nidhi.py")
START = datetime(2026, 9, 28, 9, 4)      # Monday; month end on Wednesday 30 Sep -> sleeve reset on 1 Oct
DAYS = 5
SPEED = 600.0


def load_program():
    spec = importlib.util.spec_from_file_location("akshaya_nidhi_smoke", PROGRAM)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class Clock:
    def __init__(self, start):
        self.t0, self.start = time.time(), start

    def now(self):
        return self.start + timedelta(seconds=(time.time() - self.t0) * SPEED)


class FakeAPI:
    """The SmartConnect calls the program makes, answered from the bhavcopy."""

    def __init__(self, rows, clock, cash):
        self.rows, self.clock, self.cash = rows, clock, cash
        self.orders, self.hold, self.n = {}, {}, 0
        self.placed = []

    def _row(self, sym):
        d = self.clock.now().date().isoformat()
        r = self.rows.get(d)
        return None if r is None or sym not in r.index else r.loc[sym]

    def getMarketData(self, mode, toks):
        out = []
        for tok in toks["NSE"]:
            sym = tok[3:]
            r = self._row(sym)
            if r is not None:
                out.append({"symbolToken": tok, "ltp": float(r.close), "open": float(r.open),
                            "close": float(r.prevclose), "tradeVolume": float(r.volume)})
        return {"status": True, "data": {"fetched": out}}

    def placeOrder(self, p):
        r = self._row(p["tradingsymbol"][:-3])
        if r is None:
            return None
        self.n += 1
        oid = f"F{self.n}"
        q, px = int(p["quantity"]), float(r.open)
        sym = p["tradingsymbol"][:-3]
        if p["transactiontype"] == "SELL":
            q = min(q, self.hold.get(sym, 0))
            self.hold[sym] = self.hold.get(sym, 0) - q
            self.cash += q * px
        else:
            self.hold[sym] = self.hold.get(sym, 0) + q
            self.cash -= q * px
        self.orders[oid] = {"orderid": oid, "status": "complete", "filledshares": str(q), "averageprice": str(px),
                            "text": ""}
        self.placed.append((p["transactiontype"], sym, q))
        return oid

    def orderBook(self):
        return {"status": True, "data": list(self.orders.values())}

    def holding(self):
        return {"status": True, "data": [{"tradingsymbol": f"{s}-EQ", "quantity": q, "realisedquantity": q,
                                          "t1quantity": 0} for s, q in self.hold.items() if q > 0]}

    def rmsLimit(self):
        return {"status": True, "data": {"net": str(self.cash)}}

    def cancelOrder(self, oid, variety):
        return {"status": True}


def main():
    variant = sys.argv[1] if len(sys.argv) > 1 else "paper"
    P = load_program()
    clock = Clock(START)
    P.now_ist = clock.now
    P.LOOP_SEC, P.STATUS_SEC, P.FILL_WAIT_SEC = 0.05, 0.2, 5.0
    tmp = Path(tempfile.mkdtemp(prefix="akshaya_smoke_"))
    P.HERE, P.DATA_DIR = tmp, tmp / "akshaya_nidhi_data"
    P.STATUS_FILE, P.CONTROL_FILE = tmp / "akshaya_nidhi_status.json", tmp / "gk50k_control.json"
    P.ALGO_ID = "akshaya_nidhi"
    b = pd.read_parquet(E.PATH)
    b = b[(b.TradeDate >= "2025-06-01") & (b.TradeDate <= "2026-10-09") & (b.Close > 0) & (b.Open > 0)]
    b = b.rename(columns={"Symbol": "sym", "Open": "open", "High": "high", "Low": "low", "Close": "close",
                          "Volume": "volume"})
    b["prevclose"] = np.nan
    rows = {d.date().isoformat(): g.drop(columns="TradeDate").set_index("sym") for d, g in b.groupby("TradeDate")}

    def fake_fetch(self, d):
        ds = d.isoformat()
        if datetime(d.year, d.month, d.day, 18, 0) > clock.now():
            return "error"                                   # not published yet
        if ds not in rows:
            return "closed"
        self.put(ds, rows[ds].reset_index())
        return "ok"

    P.DataStore.fetch_nse = fake_fetch
    P.DataStore.ensure.__defaults__ = (lambda: False, 2000)
    P.time.sleep = lambda s, _sleep=time.sleep: _sleep(min(s, 0.05))
    mode = "live" if variant == "live-fake" else "paper"
    api = FakeAPI(rows, clock, 80_000.0) if variant != "paper" else None

    def fake_login(self):
        if api is None:
            P.log("WARNING: no Angel credentials, so paper fills wait for the next bhavcopy (fills at the open)")
            return
        self.api = api
        self.tokens = {s: f"TOK{s}" for s in b.sym.unique()}
        P.log("logged in to Angel (fake)")

    P.Broker.login = fake_login
    P.Broker.load_tokens = lambda self, cache: None
    statuses = []
    ds = P.DataStore(P.DATA_DIR)                 # history as of the first morning (the --fetch step)
    clock.start, clock.t0 = START.replace(hour=8, minute=0), time.time()
    ds.ensure(START.date())
    print(f"history before the first run: {len(ds.sessions(START.date()))} sessions", flush=True)

    # the program is restarted each morning, as the server does (start 09:05, SIGINT at 15:25)
    results = []
    day = START
    for k in range(DAYS):
        if day.weekday() >= 5:
            day += timedelta(days=1)
            continue
        clock.start, clock.t0 = day.replace(hour=9, minute=4), time.time()
        P.STOP_REQUESTED = False
        stop_at = day.replace(hour=15, minute=25)

        def stopper(stop_at=stop_at):
            while clock.now() < stop_at:
                time.sleep(0.05)
                if len(statuses) < 10_000:
                    try:
                        statuses.append(json.loads(P.STATUS_FILE.read_text()))
                    except (OSError, ValueError):
                        pass
            P.STOP_REQUESTED = True

        th = threading.Thread(target=stopper, daemon=True)
        th.start()
        app = P.App(mode)
        t0 = time.time()
        rc = app.run()
        results.append((day.date().isoformat(), rc, round(time.time() - t0, 1)))
        th.join()
        day += timedelta(days=1)
    st = json.loads((tmp / f"akshaya_nidhi_state_{mode}.json").read_text())
    final = json.loads(P.STATUS_FILE.read_text())
    tf = tmp / ("akshaya_nidhi_trades_paper.csv" if mode == "paper" else "akshaya_nidhi_trades.csv")
    trades = pd.read_csv(tf) if tf.exists() else pd.DataFrame()
    running = [s for s in statuses if s.get("state") == "RUNNING"]
    print("\n=== smoke summary:", variant, "===")
    print("runs (day, exit code, seconds):", results)
    print("final status:", final)
    print("status samples:", len(running), "phases:", sorted({s.get("phase") for s in running}))
    print("every RUNNING status has ts/pid/equity:", all({"ts", "pid", "equity"} <= set(s) for s in running))
    print("books:", {x["name"]: (round(x["cash"], 2), {s: h["qty"] for s, h in x["hold"].items()}) for x in st["books"]})
    print("equity", st["equity"], "last data day", st["last_data_day"], "queue", [(o["side"], o["sym"], o["status"])
                                                                                   for o in st["queue"]][-8:])
    print("trades rows:", len(trades))
    if len(trades):
        print(trades[["entry_ts", "exit_ts", "tsym", "qty", "entry_prem", "exit_prem", "net", "reason"]].to_string())
    if api is not None:
        print("fake Angel orders:", api.placed)
        print("fake Angel holdings:", {s: q for s, q in api.hold.items() if q})
    ok = all(rc == 0 for _, rc, _ in results) and final.get("state") == "STOPPED" and running
    print("SMOKE", "OK" if ok else "FAILED", "| folder", tmp)
    if ok:
        shutil.rmtree(tmp, ignore_errors=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
