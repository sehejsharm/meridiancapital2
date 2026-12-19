"""Replay of programs/trishul.py on real NSE data, against the research backtest.

    MERIDIAN_DATA=<root> MERIDIAN_SPLIT_CONFIRM=1 python -m research.replay_trishul [start] [end]

The program's own pure functions (compute_features, tranche_decide, gold_decide, mix_transfer, paper_execute,
mark_book) are driven session by session: decisions at each close, fills at the next open with 0.1% slippage,
exactly the order of events the program follows each morning. Three checks:

A. the three momentum tranches alone (Rs 50,000 / 3 each, no brokerage, no symbol cap) against
   research/mom3.tranches(mom4.R16) = three runs of research/mom2.sim, the backtest engine;
B. the gold book alone (parks in cash, Rs 20 brokerage) against research/sleeves.gold_sleeve;
C. the program as deployed: 65/35 books, month-end cash transfers, gold sleeve parked in LIQUIDBEES (flat
   price in the bhavcopy, so it earns nothing here), brokerage min(Rs 20, 0.1%), 45% symbol cap; and C2, the
   same with the gold sleeve's idle cash credited 4.5% a year as the backtest assumed. Both against the
   report's balanced curve (research/report_balanced.build_curves + mom5.mix).
"""
from __future__ import annotations

import importlib.util
import os
import sys
import time

import numpy as np
import pandas as pd

from research import equity as E
from research import mom5 as F5
from research import report_balanced as RB
from research import sleeves as SL

PROGRAM = os.path.join(os.path.dirname(__file__), "..", "programs", "trishul.py")
CAP = 50_000.0


def load_program():
    spec = importlib.util.spec_from_file_location("trishul", PROGRAM)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def raw_panel():
    """The bhavcopy as research/equity.panel reads it, before any adjustment."""
    b = pd.read_parquet(E.PATH)
    b = b[(b.Close > 0) & (b.Open > 0)]
    f = {k: b.pivot_table(index="TradeDate", columns="Symbol", values=k, aggfunc="last")
         for k in ("Open", "High", "Low", "Close", "Volume")}
    dates, syms = f["Close"].index, list(f["Close"].columns)
    arr = [f[k].reindex(index=dates, columns=syms).to_numpy(float) for k in ("Open", "High", "Low", "Close", "Volume")]
    return dates, syms, arr


def replay(P, F, start, end, *, books, brk_mom, brk_gold, reserve, use_cap, mix, gold_cash_yield=0.0,
           lookahead_exit=False, streak_halt=None, dd_halt=None, fill="open"):
    """dd_halt: the program's drawdown halt (no new buys while equity < peak x (1 - dd_halt)); None = off.
    fill: "open" = next session's open (the program); "close_same" = the deciding session's close (orders sent
    near the close on that day's prices); "close_next" = the next session's close.
    lookahead_exit: a name that stops trading (rename, delisting) is sold at its last price at once if it
    does not trade again within 6 sessions, as research/mom2.sim does (it peeks ahead). Without it, the
    program's rule: retry for SELL_RETRY_DAYS sessions, then out at the last price."""
    dates = F["dates"]
    t0 = int(np.searchsorted(dates, pd.Timestamp(start)))
    t1 = int(np.searchsorted(dates, pd.Timestamp(end), side="right")) - 1
    kind = {b["name"]: b["kind"] for b in books}
    queue, trades, eq, seq = [], [], [], 0
    session_pnl, last_streak, sit_out, deferred = {}, 0, False, []
    cy = (1 + gold_cash_yield) ** (1 / 248) - 1
    for t in range(t0, t1 + 1):
        v = P.day_view(F, t)
        day = dates[t].date().isoformat()
        ix, O = v["ix"], v["open"]

        def px(s):
            j = ix.get(s)
            if fill == "open":
                p = float(O[j]) if j is not None else np.nan
            elif fill == "close_next":
                p = float(F["C"][t, j]) if j is not None else np.nan
            else:
                p = float(F["C"][t - 1, j]) if j is not None else np.nan
            if lookahead_exit and j is not None and not np.isfinite(p) and not np.isfinite(F["C"][t:t + 6, j]).any():
                p = float(F["close_ff"][t, j])
            return p

        retry = []
        if sit_out:                    # the losing-streak guard: this session's buys wait one session
            deferred = [o for o in queue if o["side"] == "BUY"]
            queue = [o for o in queue if o["side"] != "BUY"]
            sit_out = False
        elif deferred:
            queue, deferred = queue + deferred, []
        if dd_halt and eq and eq[-1] < max(eq) * (1 - dd_halt):
            queue = [o for o in queue if o["side"] != "BUY"]
        n0 = len(trades)
        for k, brk in (("mom", brk_mom), ("gold", brk_gold)):
            bk = [b for b in books if b["kind"] == k]
            qs = [o for o in queue if kind[o["book"]] == k]
            if bk and qs:
                tr, rt, seq = P.paper_execute(bk, qs, px, day, f"{day}T09:15:00", brk_fn=brk, seq0=seq,
                                              reserve=reserve, use_cap=use_cap)
                trades += tr
                retry += rt
        queue = retry
        if streak_halt and len(trades) > n0:
            session_pnl[day] = sum(x["net"] for x in trades[n0:])
            streak = P.losing_streak(session_pnl)
            sit_out = streak >= streak_halt and streak != last_streak
            last_streak = streak
        if cy:
            for b in books:
                if b["kind"] == "gold" and P.GOLD not in b["hold"]:
                    b["cash"] += max(b["cash"], 0.0) * cy
        for b in books:
            P.mark_book(b, v, day)
        eq.append(sum(P.book_equity(b) for b in books))
        if t == t1:
            break
        isreb = {b["name"]: P.month_pos(dates, t) == b["off"] for b in books if b["kind"] == "mom"}
        pending = {}
        for o in queue:
            if o["side"] == "SELL":
                pending.setdefault(o["book"], set()).add(o["sym"])
        pending = {k: frozenset(x) for k, x in pending.items()}
        if mix:
            month_end = dates[t].month != dates[t + 1].month
            queue += P.decide_all(books, v, isreb, month_end, pending)
        else:
            for b in books:
                if b["kind"] == "mom":
                    queue += P.tranche_decide(b, v, isreb[b["name"]], pending.get(b["name"], frozenset()))
                else:
                    queue += P.gold_decide(b, v)
    return pd.Series(eq, index=dates[t0:t1 + 1]), trades


def stats(e: pd.Series) -> dict:
    yrs = (e.index[-1] - e.index[0]).days / 365.25
    dd = (e / e.cummax() - 1).min()
    return {"end_rs": round(CAP * e.iloc[-1] / e.iloc[0]), "cagr%": round(100 * ((e.iloc[-1] / e.iloc[0]) ** (1 / yrs) - 1), 2),
            "maxdd%": round(100 * dd, 2)}


def compare(name, prog: pd.Series, ref: pd.Series, out: list):
    ref = ref.reindex(prog.index).ffill()
    ref = ref.fillna(ref.dropna().iloc[0])        # gold sleeve: cash (NaN in the backtest) before GOLDBEES listed
    a, b = prog / prog.iloc[0], ref / ref.iloc[0]
    gap = (a / b - 1).abs()
    sp, sr = stats(a), stats(b)
    out.append({"check": name, "program_cagr%": sp["cagr%"], "backtest_cagr%": sr["cagr%"], "program_maxdd%": sp["maxdd%"],
                "backtest_maxdd%": sr["maxdd%"], "program_end_rs": sp["end_rs"], "backtest_end_rs": sr["end_rs"],
                "max_gap%": round(100 * gap.max(), 3), "median_gap%": round(100 * gap.median(), 4),
                "days_within_0.1%": round(100 * (gap < 0.001).mean(), 1)})
    print(out[-1], flush=True)


def main():
    assert E.SPLIT_CONFIRM, "run with MERIDIAN_SPLIT_CONFIRM=1 (the program always confirms splits)"
    start = sys.argv[1] if len(sys.argv) > 1 else "2006-02-01"
    end = sys.argv[2] if len(sys.argv) > 2 else "2026-11-13"
    P = load_program()
    t = time.time()
    dates, syms, (O, H, L, C, V) = raw_panel()
    F = P.compute_features(dates, syms, O, H, L, C, V)
    print(f"features: {len(dates)} sessions x {len(F['syms'])} symbols in {time.time() - t:.0f}s", flush=True)
    RB.START, RB.END = start, end
    curves, _ = RB.build_curves(1.0)
    ref_bal = F5.mix(curves, {"mom": 0.65, "gold": 0.35, "etf": 0.0, "cash": 0.0})
    eg_ref, _ = SL.gold_sleeve(CAP, start, end, True)
    rows = []

    def tranches(cash):
        return [P.new_book(f"T{i + 1}", "mom", cash, off) for i, off in enumerate(P.TRANCHE_OFFSETS)]

    zero = lambda x: 0.0  # noqa: E731
    e, tr = replay(P, F, start, end, books=tranches(CAP / 3), brk_mom=zero, brk_gold=zero, reserve=0.0,
                   use_cap=False, mix=False, lookahead_exit=True)
    compare("A momentum tranches vs mom2.sim (backtest's exit for vanished names)", e, curves["mom"], rows)
    e, tr = replay(P, F, start, end, books=tranches(CAP / 3), brk_mom=zero, brk_gold=zero, reserve=0.0,
                   use_cap=False, mix=False)
    compare("A2 as A, program's exit for vanished names", e, curves["mom"], rows)
    P.GOLD_IDLE_TO_LIQUID = False
    e, _ = replay(P, F, start, end, books=[P.new_book("G", "gold", CAP)], brk_mom=zero, brk_gold=lambda x: 20.0,
                  reserve=0.0, use_cap=False, mix=False)
    compare("B gold book vs sleeves.gold_sleeve", e, eg_ref, rows)
    P.GOLD_IDLE_TO_LIQUID = True
    full = tranches(CAP * P.MOM_WEIGHT / 3) + [P.new_book("G", "gold", CAP * P.GOLD_WEIGHT)]
    e, trc = replay(P, F, start, end, books=full, brk_mom=P.brokerage, brk_gold=P.brokerage, reserve=P.BROKERAGE_RS * 1.2,
                    use_cap=True, mix=True)
    compare("C program as deployed vs report curve", e, ref_bal, rows)
    eC = e
    P.GOLD_IDLE_TO_LIQUID = False
    full = tranches(CAP * P.MOM_WEIGHT / 3) + [P.new_book("G", "gold", CAP * P.GOLD_WEIGHT)]
    e, _ = replay(P, F, start, end, books=full, brk_mom=P.brokerage, brk_gold=P.brokerage, reserve=P.BROKERAGE_RS * 1.2,
                  use_cap=True, mix=True, gold_cash_yield=0.045)
    compare("C2 as C, idle gold cash at 4.5%", e, ref_bal, rows)
    P.GOLD_IDLE_TO_LIQUID = True
    res = pd.DataFrame(rows)
    pd.set_option("display.width", 250)
    print(res.to_string(index=False))
    p = pd.Series([x["net"] for x in trc])
    days = pd.Series(p.values, index=[x["exit_ts"][:10] for x in trc]).groupby(level=0).sum()
    runs = [len(x) for x in "".join("L" if x < 0 else "W" for x in days).split("W")]
    dr = eC.pct_change().dropna()
    wk = eC.resample("W").last().pct_change().dropna()
    print(f"\nprogram as deployed: {len(p)} sells, PF {p[p > 0].sum() / -p[p < 0].sum():.2f}")
    print(f"guards over {len(eC)} sessions: day loss >= {P.DAILY_LOSS_LIMIT_PCT:.0%}: {(dr <= -P.DAILY_LOSS_LIMIT_PCT).sum()} days; "
          f"week loss >= {P.WEEKLY_LOSS_LIMIT_PCT:.0%}: {(wk <= -P.WEEKLY_LOSS_LIMIT_PCT).sum()} weeks; "
          f"losing-session streaks >= {P.CONSEC_LOSS_HALT}: {sum(r >= P.CONSEC_LOSS_HALT for r in runs)} (longest {max(runs)}); "
          f"drawdown beyond -{P.MAX_DRAWDOWN_STOP:.0%}: {((eC / eC.cummax() - 1) <= -P.MAX_DRAWDOWN_STOP).sum()} days")
    for a, b in (("2006-02-01", "2018-06-30"), ("2018-07-01", "2026-08-05"), (start, end)):
        print(f"  {a}..{b}: program {stats(eC.loc[a:b])}  backtest {stats(ref_bal.loc[a:b])}")
    out = os.path.join(E.D.DATA, "cache")
    os.makedirs(out, exist_ok=True)
    res.to_csv(f"{out}/replay_trishul.csv", index=False)
    pd.DataFrame({"program": eC, "backtest": ref_bal.reindex(eC.index).ffill() * eC.iloc[0]}).to_csv(
        f"{out}/replay_trishul_equity.csv")


if __name__ == "__main__":
    main()
