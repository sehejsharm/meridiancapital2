"""Round 14: the user's 30-minute VWAP rule, tested on its own and alongside the momentum + gold portfolio.

Rule as specified:
  * 5-minute bars; rolling VWAP of the last 60 minutes (12 bars of typical price x volume / volume).
  * Checked at each 30-minute candle close (09:45, 10:15, ... 15:15). Close of that candle above the
    rolling VWAP -> be long; below -> sell (exit a long; in the long/short variant, go short).
  * Exit: the opposite signal at a later check, an initial stop-loss, or a trailing stop.
  * Target: chosen per stock on a training split, then tested on the later split.

Data: AI-king 1-minute NSE bars with volume, the only free minute data with volume found, which covers
RELIANCE, TCS and BHARTIARTL (file AIRTEL) from 2023-08-10 to 2026-03-09. Train 2023-08-10..2024-12-31,
test 2025-01-01..2026-03-09. A broader check on Yahoo 5-minute bars (last 60 days, ~290 stocks) is in
`broad()`.

Execution: a decision on a candle's close fills at the next 5-minute bar's open, plus slippage. Stops
and targets are watched on 5-minute bars; a gap through the level fills at the bar's open; if a stop and
a target are both inside one bar, the stop is assumed. Intraday variants square off at the 15:20 bar's
open. Charges: intraday (MIS) as round 10; positional long-only (CNC) as round 8 delivery charges.

Modes: "mis_ls" intraday long and short (shorts are only possible intraday in Indian cash equities);
"mis_l" intraday long only; "cnc_l" long only held overnight (delivery).
"""
from __future__ import annotations

import itertools
import os
import sys
from functools import lru_cache
from multiprocessing import Pool

import numpy as np
import pandas as pd
from numba import njit

ROOT = os.environ.get("MERIDIAN_DATA", "/home/user/meridian_data")
FILES = {"RELIANCE": "RELIANCE", "TCS": "TCS", "BHARTIARTL": "AIRTEL"}
TRAIN = ("2023-08-10", "2024-12-31")
TEST = ("2025-01-01", "2026-03-09")
SLIP = 0.0003            # per fill, mega-cap stocks; sensitivity 0 and 0.05%
NOTIONAL = 100_000.0     # rupee size used only for the fixed parts of the charges


@lru_cache(None)
def bars5(sym: str) -> pd.DataFrame:
    x = pd.read_parquet(f"{ROOT}/hf/aiking/{FILES[sym]}_1min.parquet")
    x = x.between_time("09:15", "15:29")
    r = x.resample("5min", label="left", closed="left")
    b = pd.DataFrame({"o": r.Open.first(), "h": r.High.max(), "l": r.Low.min(), "c": r.Close.last(),
                      "v": r.Volume.sum()}).dropna(subset=["o"])
    return b


def arrays(b: pd.DataFrame, win: int = 12, reset: bool = True):
    tp = (b.h + b.l + b.c) / 3.0
    day = pd.Series(b.index.normalize(), index=b.index)
    pv, v = tp * b.v, b.v.astype(float)
    if reset:
        g = day.values
        spv = pv.groupby(g).rolling(win, min_periods=1).sum().reset_index(level=0, drop=True)
        sv = v.groupby(g).rolling(win, min_periods=1).sum().reset_index(level=0, drop=True)
        nb = day.groupby(g).cumcount() + 1
    else:
        spv, sv = pv.rolling(win, min_periods=1).sum(), v.rolling(win, min_periods=1).sum()
        nb = pd.Series(win, index=b.index)
    vw = (spv / sv).where(sv > 0).ffill().values
    tmin = (b.index.hour * 60 + b.index.minute).values
    # a 30-minute candle ends at the close of the 5-minute bar starting 25 minutes after its start;
    # NSE 30-min candles start 09:15, 09:45, ... -> decision bars start at 09:40, 10:10, ..., 15:10
    dec = ((tmin - (9 * 60 + 40)) % 30 == 0) & (tmin >= 9 * 60 + 40) & (tmin <= 15 * 60 + 10)
    full = nb.values >= win if reset else np.ones(len(b), bool)
    dnum = ((b.index.normalize() - pd.Timestamp("2000-01-01")).days).values.astype(np.int64)
    return (b.o.values, b.h.values, b.l.values, b.c.values, vw, dec & full, tmin.astype(np.int64), dnum)


@njit(cache=True)
def _sim(o, h, l, c, vw, dec, tmin, dnum, mode, band, stop, trail, tgt, fresh, slip):
    """Returns trades as rows: entry_idx, exit_idx, side, entry_px, exit_px, reason.
    mode 0 mis_ls, 1 mis_l, 2 cnc_l. Prices include slippage. reason 0 signal 1 stop 2 trail 3 target 4 eod."""
    n = len(o)
    out = np.zeros((n, 6))
    k = 0
    pos = 0
    ep = 0.0
    ei = 0
    ext = 0.0          # best price since entry
    pend = 0           # pending order at next open: +1 long, -1 short, 0 none, 9 = flatten
    blocked = 0        # with fresh: the side that was stopped out, until the signal flips
    sq = 15 * 60 + 20
    for i in range(n):
        newday = i == 0 or dnum[i] != dnum[i - 1]
        # a day missing its 15:20 bar: close an intraday position at the previous bar's close
        if newday and i > 0 and mode < 2:
            if pos != 0:
                xp = c[i - 1] * (1 - slip) if pos > 0 else c[i - 1] * (1 + slip)
                out[k, 0] = ei; out[k, 1] = i - 1; out[k, 2] = pos; out[k, 3] = ep; out[k, 4] = xp; out[k, 5] = 4
                k += 1
                pos = 0
            pend = 0
        # 1. execute pending order at this bar's open
        if pend != 0:
            if pos != 0 and (pend == 9 or pend != pos):
                xp = o[i] * (1 - slip) if pos > 0 else o[i] * (1 + slip)
                out[k, 0] = ei; out[k, 1] = i; out[k, 2] = pos; out[k, 3] = ep; out[k, 4] = xp; out[k, 5] = 0
                k += 1
                pos = 0
            if pend == 1 or pend == -1:
                if pos == 0 and not (mode < 2 and tmin[i] >= sq):
                    pos = pend
                    ep = o[i] * (1 + slip) if pos > 0 else o[i] * (1 - slip)
                    ei = i
                    ext = o[i]
            pend = 0
        # 2. intraday square-off
        if mode < 2 and pos != 0 and tmin[i] >= sq:
            xp = o[i] * (1 - slip) if pos > 0 else o[i] * (1 + slip)
            out[k, 0] = ei; out[k, 1] = i; out[k, 2] = pos; out[k, 3] = ep; out[k, 4] = xp; out[k, 5] = 4
            k += 1
            pos = 0
        # 3. stops and target on this bar
        if pos != 0:
            ref = ep / (1 + slip) if pos > 0 else ep / (1 - slip)
            if pos > 0:
                sl = -1.0
                why = 1
                if stop > 0:
                    sl = ref * (1 - stop)
                if trail > 0 and ext * (1 - trail) > sl:
                    sl = ext * (1 - trail)
                    why = 2
                tp = ref * (1 + tgt) if tgt > 0 else 1e18
                if sl > 0 and l[i] <= sl:
                    xp = min(o[i], sl) * (1 - slip)
                    out[k, 0] = ei; out[k, 1] = i; out[k, 2] = pos; out[k, 3] = ep; out[k, 4] = xp; out[k, 5] = why
                    k += 1; pos = 0; blocked = 1
                elif h[i] >= tp:
                    xp = max(o[i], tp) * (1 - slip)
                    out[k, 0] = ei; out[k, 1] = i; out[k, 2] = pos; out[k, 3] = ep; out[k, 4] = xp; out[k, 5] = 3
                    k += 1; pos = 0; blocked = 1
                else:
                    ext = max(ext, h[i])
            else:
                sl = 1e18
                why = 1
                if stop > 0:
                    sl = ref * (1 + stop)
                if trail > 0 and ext * (1 + trail) < sl:
                    sl = ext * (1 + trail)
                    why = 2
                tp = ref * (1 - tgt) if tgt > 0 else -1.0
                if h[i] >= sl:
                    xp = max(o[i], sl) * (1 + slip)
                    out[k, 0] = ei; out[k, 1] = i; out[k, 2] = pos; out[k, 3] = ep; out[k, 4] = xp; out[k, 5] = why
                    k += 1; pos = 0; blocked = -1
                elif l[i] <= tp:
                    xp = min(o[i], tp) * (1 + slip)
                    out[k, 0] = ei; out[k, 1] = i; out[k, 2] = pos; out[k, 3] = ep; out[k, 4] = xp; out[k, 5] = 3
                    k += 1; pos = 0; blocked = -1
                else:
                    ext = min(ext, l[i])
        # 4. decision at a 30-minute candle close
        if dec[i] and i + 1 < n:
            want = 0
            if c[i] > vw[i] * (1 + band):
                want = 1
            elif c[i] < vw[i] * (1 - band):
                want = -1
            if want != 0 and want != blocked:
                blocked = 0
            if mode == 1 or mode == 2:
                if pos > 0 and want == -1:
                    pend = 9
                elif pos == 0 and want == 1 and not (fresh and blocked == 1):
                    pend = 1
            else:
                if pos != 0 and want == -pos:
                    pend = want if not (fresh and blocked == want) else 9
                elif pos == 0 and want != 0 and not (fresh and blocked == want):
                    pend = want
            # intraday: no new entries from the 15:10 bar (fill would be at 15:15, five minutes before square-off)
            if mode < 2 and tmin[i] >= 15 * 60 + 10 and (pend == 1 or pend == -1):
                pend = 9 if pos != 0 else 0
    return out[:k]


def cost_mis(e, x, side):
    buy, sell = (e, x) if side > 0 else (x, e)
    q = NOTIONAL / e
    tb, ts = buy * q, sell * q
    brk = min(20, 0.0003 * tb) + min(20, 0.0003 * ts)
    exch, sebi = (tb + ts) * 0.0000297, (tb + ts) * 1e-6
    return (brk + exch + sebi + ts * 0.00025 + tb * 0.00003 + 0.18 * (brk + exch + sebi)) / NOTIONAL


def cost_cnc(e, x):
    q = NOTIONAL / e

    def side(px, sell):
        turn = px * q
        exch, sebi = turn * 0.0000297, turn * 1e-6
        tax = turn * 0.001 + (0.0 if sell else turn * 0.00015)
        return 20.0 + exch + sebi + tax + 0.18 * (20.0 + exch + sebi) + (15.93 if sell else 0.0)
    return (side(e, False) + side(x, True)) / NOTIONAL


MODES = {"mis_ls": 0, "mis_l": 1, "cnc_l": 2}


def trades(sym, p, slip=SLIP):
    b = bars5(sym)
    a = _arr(sym, p.get("reset", True))
    t = _sim(*a, MODES[p["mode"]], p.get("band", 0.0), p.get("stop", 0.0), p.get("trail", 0.0),
             p.get("tgt", 0.0), p.get("fresh", False), slip)
    if len(t) == 0:
        return pd.DataFrame(columns=["entry", "exit", "side", "e", "x", "why", "ret"])
    df = pd.DataFrame(t, columns=["ei", "xi", "side", "e", "x", "why"])
    df["entry"] = b.index[df.ei.astype(int)]
    df["exit"] = b.index[df.xi.astype(int)]
    gross = df.side * (df.x / df.e - 1)
    if p["mode"] == "cnc_l":
        # a same-day round trip in a delivery account is charged as intraday
        same = df.entry.dt.date == df.exit.dt.date
        cst = np.where(same, [cost_mis(e, x, 1) for e, x in zip(df.e, df.x)],
                       [cost_cnc(e, x) for e, x in zip(df.e, df.x)])
    else:
        cst = np.array([cost_mis(e, x, s) for e, x, s in zip(df.e, df.x, df.side)])
    df["gross"] = gross
    df["ret"] = gross - cst
    df["sym"] = sym
    return df


_ARR = {}


def _arr(sym, reset):
    key = (sym, reset)
    if key not in _ARR:
        _ARR[key] = arrays(bars5(sym), reset=reset)
    return _ARR[key]


def daily(sym, p, start, end, slip=SLIP):
    """Daily mark-to-market return of a sleeve that puts its whole capital in this stock's signal
    at 1x (no MIS leverage). Positions held overnight (cnc_l) are marked at each day's close."""
    b = bars5(sym)
    df = trades(sym, p, slip)
    days = pd.DatetimeIndex(sorted(set(b.index.normalize())))
    days = days[(days >= pd.Timestamp(start)) & (days <= pd.Timestamp(end))]
    r = pd.Series(0.0, index=days)
    if len(df) == 0:
        return r, df
    df = df[(df.entry >= pd.Timestamp(start)) & (df.entry <= pd.Timestamp(end) + pd.Timedelta(days=1))]
    close = b.c.groupby(b.index.normalize()).last()
    for t in df.itertuples():
        d0, d1 = t.entry.normalize(), t.exit.normalize()
        if d0 == d1:
            if d0 in r.index:
                r[d0] += t.ret
            continue
        # multi-day long: log-chain marks so the trade's total equals its net return
        seg = close.loc[d0:d1]
        marks = [t.e] + list(seg.iloc[:-1].values) + [t.x]
        rets = np.array(marks[1:]) / np.array(marks[:-1]) - 1
        cst = (1 + t.gross) / (1 + t.ret)  # cost factor, applied on the entry day
        for d, x in zip(seg.index, rets):
            if d in r.index:
                r[d] += x
        if d0 in r.index:
            r[d0] += 1 / cst - 1
    return r, df


def metrics_r(r: pd.Series, rets=None):
    e = (1 + r).cumprod()
    yrs = len(r) / 248.0
    cagr = e.iloc[-1] ** (1 / yrs) - 1 if yrs > 0 and e.iloc[-1] > 0 else -1.0
    dd = (e / e.cummax() - 1).min()
    sh = r.mean() / r.std() * np.sqrt(248) if r.std() > 0 else 0.0
    out = {"cagr%": round(100 * cagr, 1), "sharpe": round(sh, 2), "maxdd%": round(100 * dd, 1),
           "calmar": round(cagr / -dd, 2) if dd < 0 else np.nan}
    if rets is not None:
        g, ls = rets[rets > 0].sum(), -rets[rets < 0].sum()
        out.update({"pf": round(g / ls, 2) if ls > 0 else np.nan, "trades": int(len(rets)),
                    "bps/trade": round(1e4 * rets.mean(), 1) if len(rets) else np.nan,
                    "win%": round(100 * (rets > 0).mean(), 1) if len(rets) else np.nan})
    return out


def grid():
    G = []
    for mode in ["mis_ls", "mis_l", "cnc_l"]:
        for band, stop, trail, tgt, fresh, reset in itertools.product(
                [0.0, 0.001, 0.002, 0.004], [0.0, 0.005, 0.01, 0.02], [0.0, 0.005, 0.01, 0.02],
                [0.0, 0.01, 0.02, 0.04], [False, True], [True, False]):
            if mode == "cnc_l" and reset:
                continue  # an overnight hold uses the continuous window
            if tgt and mode != "cnc_l" and tgt > 0.02:
                continue
            G.append(dict(mode=mode, band=band, stop=stop, trail=trail, tgt=tgt, fresh=fresh, reset=reset))
    return G


def _eval(args):
    sym, p = args
    out = {"sym": sym, **p}
    for tag, (s, e) in [("tr", TRAIN), ("te", TEST)]:
        r, df = daily(sym, p, s, e)
        m = metrics_r(r, df.ret.values)
        out.update({f"{tag}_{k}": v for k, v in m.items()})
    return out


def study():
    G = grid()
    jobs = [(s, p) for s in FILES for p in G]
    print(len(G), "settings x", len(FILES), "stocks =", len(jobs), flush=True)
    for s in FILES:  # warm caches / compile in the parent before forking
        _arr(s, True); _arr(s, False)
    trades("TCS", G[0])
    with Pool(4) as pool:
        rows = pool.map(_eval, jobs, chunksize=20)
    df = pd.DataFrame(rows)
    df.to_csv(f"{ROOT}/round14_grid.csv", index=False)
    return df


def report(df=None):
    df = pd.read_csv(f"{ROOT}/round14_grid.csv") if df is None else df
    print("settings with PF > 1: train", round((df.tr_pf > 1).mean(), 3), "test", round((df.te_pf > 1).mean(), 3))
    print(df.groupby(["sym", "mode"])[["tr_pf", "te_pf", "tr_calmar", "te_calmar"]].median().round(2).to_string())
    d = df[df.tr_trades >= 40]
    b = d.loc[d.groupby(["sym", "mode"]).tr_calmar.idxmax()]
    cols = ["sym", "mode", "band", "stop", "trail", "tgt", "fresh", "reset", "tr_pf", "tr_calmar", "te_pf",
            "te_cagr%", "te_maxdd%", "te_calmar", "te_trades"]
    print(b[cols].to_string(index=False))


def raw_edge():
    """Bare rule, intraday long and short, no stops, zero slippage: gross bps per trade."""
    for s in FILES:
        for band in (0.0, 0.002, 0.004):
            for per, (a, b) in (("train", TRAIN), ("test", TEST)):
                df = trades(s, dict(mode="mis_ls", band=band), slip=0.0)
                df = df[(df.entry >= a) & (df.entry <= b)]
                print(f"{s:11s} band {band:.3f} {per:5s} n={len(df):4d} gross {1e4 * df.gross.mean():+6.1f} bps, "
                      f"charges {1e4 * (df.gross - df.ret).mean():.1f} bps + slippage")


def timing():
    """The rule as a buy-timing tool: first 30-min close above the 60-min VWAP vs buying at the open/close."""
    for s in FILES:
        b = bars5(s)
        o, h, l, c, vw, dec, tmin, dnum = arrays(b, reset=True)
        rows = []
        for _, ix in pd.Series(np.arange(len(b))).groupby(dnum):
            ix = ix.values
            sig = [i for i in ix if dec[i] and c[i] > vw[i] and i + 1 <= ix[-1]]
            px = o[sig[0] + 1] if sig else c[ix[-1]]
            rows.append((o[ix[0]] / px - 1, c[ix[-1]] / px - 1))
        a = np.array(rows) * 1e4
        print(f"{s:11s} days {len(a)}  saving vs open {a[:, 0].mean():+.1f} bps, vs close {a[:, 1].mean():+.1f} bps")


def momentum_overlay():
    """The rule moved to daily bars inside the round-12 momentum strategy (+20% gold core)."""
    from research import mom2 as M, mom2_study as S
    B = dict(S.FINAL, gold_core=0.2)
    cfgs = [{}]
    for n, bnd, rb in itertools.product([3, 5, 10, 20, 50], [0.0, 0.02, 0.05], [False, True]):
        cfgs.append(dict(vx=n, vx_band=bnd, vx_rebuy=rb))
    cfgs += [dict(ventry=n) for n in (3, 5, 10, 20, 50)]
    cfgs += [dict(ventry=n, vx=50, vx_band=0.05) for n in (3, 5, 10, 20, 50)]
    rows = []
    for ch in cfgs:
        r = M.evaluate(dict(B, **ch))
        rows.append({"cfg": str(ch), **{k: r[k] for k in r if k.split("_")[-1] in
                                        ("pf", "sharpe", "cagr%", "maxdd%", "calmar", "trades")}})
    df = pd.DataFrame(rows).sort_values("is_calmar", ascending=False)
    pd.set_option("display.width", 250)
    print(df.to_string(index=False))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "study"
    {"study": lambda: report(study()), "report": report, "edge": raw_edge, "timing": timing,
     "overlay": momentum_overlay}[cmd]()
