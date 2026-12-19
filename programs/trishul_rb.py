"""TRISHUL RB: Meridian program (format spec v1, see MERIDIAN_PROGRAM_FORMAT.md)

Generated from trishul.py by research/make_trishul_rb.py: the same program with two changes. A breadth
reading below 50% sells a tranche's stocks only at that tranche's rebalance, not on any day
(REGIME_DAILY = False), and the momentum sleeve has four tranches, rebalancing on trading days 1, 6, 11
and 16 (TRANCHE_OFFSETS). Meant for paper beside the live Trishul.

A slow, long-only NSE delivery portfolio. Two sleeves, re-weighted to 65 / 35 at each month end:

* Momentum, 65%, in three tranches (T1, T2, T3) that rebalance on the 1st, 8th and 14th trading day
  of each month. Each tranche holds the 3 strongest of the 200 most traded NSE stocks, ranked by
  12-month return (skipping the last month) divided by volatility, sized by inverse volatility.
  Daily exits: close below 75% of the highest close since entry, close below the 100-day average, or
  market breadth (share of the top 200 above their 200-day average) below 50%. When breadth is below
  50% at a rebalance, the tranche's money goes to GOLDBEES if gold is above its 200-day average, else
  LIQUIDBEES.
* Gold trend, 35% (book G): GOLDBEES while it closes above its 200-day average, else LIQUIDBEES.

Decisions use the previous session's NSE closing prices (official bhavcopy); orders go in at the open.
Holdings are kept overnight (delivery). On SIGINT the program cancels unfilled orders, saves its
state and exits: it does NOT sell, by the owner's decision (this departs from section 2.2 of the
format, which is written for intraday option algorithms).

The decision functions below are line-for-line ports of the research backtest (research/mom2.py
`sim` with mom4.R16, sleeves.gold_sleeve, mom5.mix); research/replay_trishul.py replays this file's
own functions on 2006-2026 NSE data and compares them with the backtest.

Run:
    python trishul.py --selftest      offline checks, no network, no credentials
    python trishul.py --fetch         download the price history only (about 300 sessions), then exit
    python trishul.py --paper         real market data, simulated fills
    python trishul.py --live          REAL MONEY (only one live algorithm at a time)

No credentials in this file. They come from the environment (ANGEL_*).
Live selling of demat holdings through the API needs DDPI (or POA) on the Angel account.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import logging
import math
import os
import re
import signal
import sys
import threading
import time
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd

# ── identity ────────────────────────────────────────────────────────────────
NAME = "Trishul RB"
VERSION = "Trishul RB v1"

# ── strategy (frozen from research rounds 16-17: do not tune here) ──────────
MOM_WEIGHT = 0.65              # momentum sleeve share, reset at each month end
GOLD_WEIGHT = 0.35             # gold-trend sleeve share
TRANCHE_OFFSETS = (0, 5, 10, 15)   # trading day of the month (0 = first) on which T1, T2, T3... rebalance
UNIVERSE_N = 200               # most traded stocks by 60-day median traded value
KEEP_RANK = 300                # columns kept for computing (any symbol ever this liquid in the window)
MIN_PRICE = 20.0
TOP_K = 3                      # stocks per tranche
BUFFER = 3.0                   # a holding is kept while it ranks within round(TOP_K x BUFFER)
SCORE_LOOKBACK = 252           # momentum: close 21 sessions ago / close 252 sessions ago - 1 ...
SCORE_SKIP = 21
VOL_WINDOW = 63                # ... divided by 63-day volatility (min 50 days), annualised x sqrt(248)
VOL_MIN = 50
TREND_SMA = 200                # buy only above the 200-day average
EXIT_SMA = 100                 # sell on a close below the 100-day average
TRAIL_STOP = 0.25              # sell on a close below 75% of the highest close since entry
BREADTH_ON = 0.50              # risk-on while >= 50% of the top 200 close above their 200-day average
REGIME_DAILY = False           # True: sell all stocks on any close with breadth below 50%; False: only at the
                               # tranche's rebalance (the "Trishul RB" paper variant, research round 18b)
SAFE_FRAC = 0.98               # share of a tranche put in the safe ETF when risk-off
GOLD_SMA_MIN = 160             # min sessions for the safe-asset gold average (tranches)
GOLD_TREND_MIN = 150           # min sessions for the gold-sleeve average
BAND_HI = 1.3                  # at a rebalance, trim a holding above 1.3x its target ...
BAND_LO = 0.7                  # ... top up one below 0.7x
GOLD, LIQUID, INDEX_ETF = "GOLDBEES", "LIQUIDBEES", "NIFTYBEES"
SAFE_SET = frozenset({GOLD, LIQUID})
SPECIALS = ("NIFTYBEES", "GOLDBEES", "LIQUIDBEES", "BANKBEES", "SILVERBEES", "JUNIORBEES", "MON100")
GOLD_IDLE_TO_LIQUID = True     # gold sleeve parks in LIQUIDBEES when gold is below trend (backtest: cash at 4.5%)
MIX_MODE = "cash"              # month-end reset: move cash between the books' ledgers; tranches settle at their
                               # own rebalances, the gold book trades its ETF ("rescale": scale every holding)
MIX_MIN_ORDER_RS = 1_000.0     # reset slices smaller than this are left alone
SPLIT_FACTORS = (1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 10, 2 / 3, 3 / 4, 4 / 5, 3 / 5)
DEEP_FACTORS = (1 / 2, 1 / 3, 1 / 4, 1 / 5, 1 / 6, 1 / 10, 1 / 20, 1 / 50, 1 / 100, 2 / 5, 1 / 3)

# ── costs (Angel delivery; equity in live comes from Angel, these are estimates) ─
SLIPPAGE = 0.001               # paper fills: 0.1% worse than the quoted open
BROKERAGE_RS = 20.0            # per order, capped at ...
BROKERAGE_PCT = 0.001          # ... 0.1% of the order value
DP_CHARGE = 15.93              # per sell

# ── windows (IST) ───────────────────────────────────────────────────────────
MARKET_OPEN = "09:15"
ENTRY_START = "09:15"          # queued orders go in from the open ...
ENTRY_CUTOFF = "15:00"         # ... a late (re)start still completes the day's orders until here
DATA_FALLBACK_AT = "09:08"     # previous session's bhavcopy still missing: try Angel daily candles
END_OF_DAY = "15:25"
LOOP_SEC = 2.0
STATUS_SEC = 3.0
MARK_SEC = 30.0
FILL_WAIT_SEC = 60.0

# ── risk guards (named constants: the owner reviews these) ──────────────────
MAX_ORDERS_DAY = 40            # orders sent per day (a busy month-start day needs about 15)
DAILY_LOSS_LIMIT_PCT = 0.06    # day's loss on the book >= 6%: no new buys today (sells still go)
WEEKLY_LOSS_LIMIT_PCT = 0.10   # week's loss >= 10%: no new buys this week
CONSEC_LOSS_HALT = 6           # this many sessions in a row with a realised loss: no new buys next session
MAX_DRAWDOWN_STOP = 0.30       # no new buys below peak book equity x (1 - this); backtest worst was -25.6%
MAX_SYMBOL_FRAC = 0.45         # one stock across all tranches at most 45% of the book
HARD_STOP_FRAC = 0.35          # intraday safety net: sell a stock trading 35% below its highest close
PRICE_SANITY = 0.20            # skip an order if the quote is >20% away from the last close (split/bad data)
QUEUE_DAYS = 3                 # held-back buys are retried this many sessions, then dropped
SELL_RETRY_DAYS = 6            # a sell that cannot fill (suspension) is retried this many sessions
PAPER_START_EQUITY = 50_000.0  # paper account size when no paper state exists yet
LIVE_CAPITAL_LIMIT = 50_000.0  # first live start: the books take at most this much of Angel's cash
HISTORY_DAYS = 300             # sessions of bhavcopy kept and used
MIN_HISTORY = 262              # fewer sessions than this: no decisions (momentum needs 253 + margin)

# ── files, all beside this program (its folder is the working directory) ───
HERE = Path(__file__).resolve().parent
ALGO_ID = os.environ.get("MERIDIAN_ALGO_ID") or Path(__file__).stem
STATE_FILE = HERE / f"{ALGO_ID}_state.json"   # set per mode in run(): paper and live never share state
STATUS_FILE = HERE / f"{ALGO_ID}_status.json"
CONTROL_FILE = HERE / "gk50k_control.json"   # name fixed by the desk
DATA_DIR = HERE / f"{ALGO_ID}_data"
CONTROL_MAX_AGE_SEC = 120.0
TRADE_FIELDS = ["entry_ts", "exit_ts", "view", "right", "strike", "expiry", "tsym", "lots", "qty",
                "entry_prem", "exit_prem", "spot_entry", "spot_exit", "peak_pct", "gross", "charges",
                "net", "reason", "hold_min", "equity"]
NSE_URL = "https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"
NSE_OLD_URL = ("https://nsearchives.nseindia.com/content/historical/EQUITIES/{d:%Y}/{mon}/"
               "cm{d:%d}{mon}{d:%Y}bhav.csv.zip")
SCRIP_MASTER_URL = "https://margincalculator.angelone.in/OpenAPI_File/files/OpenAPIScripMaster.json"

IST = timezone(timedelta(hours=5, minutes=30))
NAN = float("nan")


def now_ist() -> datetime:
    return datetime.now(IST).replace(tzinfo=None)


def hhmm(t: datetime) -> str:
    return t.strftime("%H:%M")


def log(msg: str) -> None:
    """Every printed line goes to the desk's Journal. Use the forms in the spec (ENTER, EXIT, ...)."""
    print(f"[{now_ist():%H:%M:%S}] {msg}", flush=True)


def trades_file(mode: str) -> Path:
    return HERE / (f"{ALGO_ID}_trades_paper.csv" if mode == "paper" else f"{ALGO_ID}_trades.csv")


def fin(x) -> bool:
    try:
        return math.isfinite(x)
    except TypeError:
        return False


# ═══════════════════════════════════════════════════════════════════════════
# >>> STRATEGY: pure functions, no I/O. research/replay_trishul.py calls these same functions.
# ═══════════════════════════════════════════════════════════════════════════
def brokerage(turn: float) -> float:
    return min(BROKERAGE_RS, BROKERAGE_PCT * turn)


def charges(turn: float, sell: bool, brk: float) -> float:
    """Delivery charges for one order (as research/mom2.charges): brokerage, exchange 0.00297%, SEBI,
    STT 0.1% each side, stamp 0.015% on buys, GST 18% on brokerage + exchange + SEBI, DP per sell."""
    exch, sebi = turn * 0.0000297, turn * 1e-6
    return (brk + exch + sebi + turn * 0.001 + (0.0 if sell else turn * 0.00015)
            + 0.18 * (brk + exch + sebi) + (DP_CHARGE if sell else 0.0))


def _event_adjust(F: np.ndarray) -> np.ndarray:
    """Backward adjustment from per-day event factors F[t, j] (1 = none): rows before t times F[t]."""
    rev = np.cumprod(F[::-1], axis=0)[::-1]
    out = np.ones_like(F)
    out[:-1] = rev[1:]
    return out


def adjust_splits(O, H, L, C, PC=None):
    """Split and bonus adjustment, as the backtest (research/equity.panel with MERIDIAN_SPLIT_CONFIRM=1,
    then research/mom2._fix_splits). Optional PC = NSE's previous close (bhavcopy PrvsClsgPric, already
    corrected by NSE for corporate actions): where it differs from our previous close by more than 10%,
    its ratio is used as the factor. Returns adjusted O, H, L, C and a list of (t, j, factor)."""
    O, H, L, C = (np.array(a, dtype=float) for a in (O, H, L, C))
    T, N = C.shape
    pc = np.vstack([np.full((1, N), np.nan), C[:-1]])
    events = []
    F0 = np.ones((T, N))
    done = np.zeros((T, N), bool)
    with np.errstate(invalid="ignore", divide="ignore"):
        if PC is not None:
            f = np.asarray(PC, float) / pc
            m = np.isfinite(f) & ((f < 0.9) | (f > 1.1)) & (f > 0.005) & (f < 200)
            F0[m] = f[m]
            done |= m
        ro, rc = O / pc, C / pc
    fac = np.array(SPLIT_FACTORS)
    for t, j in np.argwhere(np.isfinite(ro) & (ro < 0.85) & ~done):
        k = int(np.argmin(np.abs(fac - ro[t, j])))
        if abs(ro[t, j] / fac[k] - 1) < 0.03 and abs(rc[t, j] / fac[k] - 1) < 0.15:
            F0[t, j] = fac[k]
    for t, j in np.argwhere(F0 != 1.0):
        events.append((int(t), int(j), float(F0[t, j])))
    a1 = _event_adjust(F0)
    O, H, L, C = O * a1, H * a1, L * a1, C * a1
    # second pass: deep factors (1:100 unit splits, large bonuses) whose open or close is within 8%
    pc = np.vstack([np.full((1, N), np.nan), C[:-1]])
    with np.errstate(invalid="ignore", divide="ignore"):
        ro, rc = O / pc, C / pc
        low = np.fmin(ro, rc) < 0.6
    deep = np.array(DEEP_FACTORS)
    F1 = np.ones((T, N))
    for t, j in np.argwhere(low & ~done):
        best = None
        for r in (ro[t, j], rc[t, j]):
            if not np.isfinite(r):
                continue
            k = int(np.argmin(np.abs(deep - r)))
            if abs(r / deep[k] - 1) < 0.08:
                best = deep[k]
                break
        if best is not None and abs(rc[t, j] / best - 1) < 0.15:
            F1[t, j] = best
            events.append((int(t), int(j), float(best)))
    a2 = _event_adjust(F1)
    return O * a2, H * a2, L * a2, C * a2, events


ETF_NAME = re.compile(r"(BEES|ETF|CASE|BETA)$|^(LIQUID|SILVER|GOLD1|GOLDIETF|HDFCGOLD|HDFCSILVER|SBISILVER|SETFGOLD|"
                      r"TATAGOLD|ICICIB22|ICICILIQ|MON100|MAFANG|MAHKTECH|N100|MASPTOP50|HNGSNG)")


def etf_flags(syms, r, cols) -> np.ndarray:
    """ETFs and liquid funds that trade like stocks (excluded from the stock universe): by name, by near-zero
    volatility, or by tracking an index / gold / silver ETF (daily-return correlation > 0.95)."""
    etf = np.array([bool(ETF_NAME.search(s)) for s in syms])
    refs = [syms.index(x) for x in ("NIFTYBEES", "BANKBEES", "GOLDBEES", "SILVERBEES", "JUNIORBEES", "MON100")
            if x in syms]
    for j in cols:
        a = r[:, j]
        if np.isfinite(a).sum() > 60 and np.nanmedian(np.abs(a)) < 0.001:
            etf[j] = True
            continue
        for q in refs:
            f = np.isfinite(a) & np.isfinite(r[:, q])
            if q != j and f.sum() > 120 and np.corrcoef(a[f], r[f, q])[0, 1] > 0.95:
                etf[j] = True
                break
    return etf


def compute_features(dates, syms, O, H, L, C, V, PC=None, keep_extra=()):
    """Everything the decisions need, for every session in the window (T x K matrices). Mirrors
    research/mom2.D() and score_mat('ramom'). Columns kept: symbols ranked within KEEP_RANK at least once,
    SPECIALS and keep_extra (current holdings)."""
    C_raw = np.array(C, dtype=float)
    V = np.array(V, dtype=float)
    with np.errstate(invalid="ignore"):
        tv = pd.DataFrame(C_raw * V).rolling(60, min_periods=40).median().to_numpy()
    rank = pd.DataFrame(tv).rank(axis=1, ascending=False).to_numpy()
    rank = np.where(np.isfinite(rank), rank, 1e9)
    ever = np.nanmin(rank, axis=0) <= KEEP_RANK
    extra = set(SPECIALS) | set(keep_extra)
    keep = [j for j, s in enumerate(syms) if ever[j] or s in extra]
    syms = [syms[j] for j in keep]
    O, H, L, C_ = (np.asarray(a, float)[:, keep] for a in (O, H, L, C_raw))
    PCk = np.asarray(PC, float)[:, keep] if PC is not None else None
    O, H, L, C, events = adjust_splits(O, H, L, C_, PCk)
    rank = rank[:, keep]
    T, K = C.shape
    with np.errstate(invalid="ignore", divide="ignore"):
        lc = np.log(C)
    r = np.vstack([np.full((1, K), np.nan), np.diff(lc, axis=0)])
    sma100 = pd.DataFrame(C).rolling(EXIT_SMA, min_periods=EXIT_SMA).mean().to_numpy()
    sma200 = pd.DataFrame(C).rolling(TREND_SMA, min_periods=TREND_SMA).mean().to_numpy()
    vol63 = pd.DataFrame(r).rolling(VOL_WINDOW, min_periods=VOL_MIN).std().to_numpy() * np.sqrt(248)

    def sh(a, s):
        return np.vstack([np.full((s, a.shape[1]), np.nan), a[:-s]]) if s else a

    with np.errstate(invalid="ignore", divide="ignore"):
        score = (sh(C, SCORE_SKIP) / sh(C, SCORE_LOOKBACK) - 1) / vol63
        top = rank <= UNIVERSE_N
        breadth = np.nansum((C > sma200) & top, axis=1) / np.maximum(np.sum(top & np.isfinite(sma200), axis=1), 1)
    cols = [j for j in range(K) if np.nanmin(rank[:, j]) <= KEEP_RANK]
    etf = etf_flags(syms, r, cols)
    special = np.array([s in (GOLD, LIQUID, INDEX_ETF) for s in syms])
    with np.errstate(invalid="ignore"):
        elig = top & np.isfinite(score) & (C >= MIN_PRICE) & (C > sma200) & ~etf[None, :] & ~special[None, :]
    if GOLD in syms:
        g = syms.index(GOLD)
        cg = pd.Series(C[:, g]).ffill()
        gold_safe_ok = (cg > cg.rolling(TREND_SMA, min_periods=GOLD_SMA_MIN).mean()).to_numpy()
        with np.errstate(invalid="ignore"):
            gold_up = C[:, g] > cg.rolling(TREND_SMA, min_periods=GOLD_TREND_MIN).mean().to_numpy()
    else:
        gold_safe_ok = gold_up = np.zeros(T, bool)
    close_ff = pd.DataFrame(C).ffill().to_numpy()
    return {"dates": list(dates), "syms": syms, "ix": {s: j for j, s in enumerate(syms)}, "O": O, "C": C,
            "close_ff": close_ff, "sma100": sma100, "vol63": vol63, "score": score, "rank": rank, "elig": elig,
            "breadth": breadth, "gold_safe_ok": gold_safe_ok, "gold_up": gold_up, "etf": etf, "events": events}


def day_view(F: dict, t: int) -> dict:
    """Session t of the feature matrices, as the decision functions take it."""
    return {"syms": F["syms"], "ix": F["ix"], "close": F["C"][t], "close_ff": F["close_ff"][t], "open": F["O"][t],
            "sma100": F["sma100"][t], "vol63": F["vol63"][t], "score": F["score"][t], "elig": F["elig"][t],
            "breadth": float(F["breadth"][t]), "gold_safe_ok": bool(F["gold_safe_ok"][t]),
            "gold_up": bool(F["gold_up"][t]), "date": F["dates"][t]}


def month_pos(dates, t: int) -> int:
    """0 for the first session of t's month, 1 for the second, ..."""
    m = (dates[t].year, dates[t].month)
    k = t
    while k > 0 and (dates[k - 1].year, dates[k - 1].month) == m:
        k -= 1
    return t - k


def new_book(name: str, kind: str, cash: float, off: int = 0) -> dict:
    return {"name": name, "kind": kind, "off": off, "cash": float(cash), "hold": {}, "blocked": [], "reb_due": False}


def book_equity(book: dict) -> float:
    return book["cash"] + sum(h["qty"] * h["mark"] for h in book["hold"].values())


def mark_book(book: dict, v: dict, day: str) -> None:
    """Close of session `day`: mark holdings, raise each holding's highest close since entry."""
    for s, h in book["hold"].items():
        j = v["ix"].get(s)
        if j is None:
            continue
        if fin(v["close_ff"][j]):
            h["mark"] = float(v["close_ff"][j])
        c = v["close"][j]
        if fin(c) and day >= h["entry_day"]:
            h["peak"] = float(c) if h["peak"] <= 0 else max(h["peak"], float(c))


def _order(book, sym, side, qty, reason, buy_all=False) -> dict:
    return {"book": book["name"], "sym": sym, "side": side, "qty": int(qty), "reason": reason, "buy_all": buy_all}


def tranche_decide(book: dict, v: dict, isreb: bool, pending=frozenset()) -> list:
    """Decisions at a session's close for one momentum tranche (research/mom2.sim, config mom4.R16).
    Returns orders for the next open: sells first, then buys in priority order. `pending` = symbols whose
    earlier sell has not filled yet. Updates book['blocked'] and book['reb_due']."""
    ix, C = v["ix"], v["close"]
    hold = book["hold"]
    blocked = set(book.get("blocked", []))
    on = v["breadth"] >= BREADTH_ON

    def cl(s):
        j = ix.get(s)
        return float(C[j]) if j is not None else NAN

    sells, buys = {}, {}
    stock_hold = [s for s in hold if s not in SAFE_SET]
    for s in stock_hold:                                    # daily exits
        if s in pending:
            continue
        c = cl(s)
        if not fin(c):
            continue
        h = hold[s]
        peak = h["peak"] if h["peak"] > 0 else h["avg_px"]
        why = ""
        if c < peak * (1 - TRAIL_STOP):
            why = "STOP"
        elif c < v["sma100"][ix[s]]:
            why = "SMA"
        elif not on and REGIME_DAILY:
            why = "REGIME"
        if why:
            sells[s] = [h["qty"], why]
            if why != "REGIME":
                blocked.add(s)                              # not re-bought until the next rebalance
    if not (isreb or book.get("reb_due")):
        book["blocked"] = sorted(blocked)
        return [_order(book, s, "SELL", q, w) for s, (q, w) in sells.items()]
    blocked.clear()
    book["reb_due"] = False
    equity = book_equity(book)
    sc, ok = v["score"], v["elig"]
    cand = np.flatnonzero(ok)
    cand = cand[np.argsort(-sc[cand], kind="stable")][: max(int(TOP_K * BUFFER) + TOP_K, 1)]
    ranked = [v["syms"][j] for j in cand]
    target = []
    if on:
        zone = set(ranked[: int(round(TOP_K * BUFFER))])
        target = [s for s in stock_hold if s in zone and s not in sells and s not in pending]
        for s in ranked:
            if len(target) >= TOP_K:
                break
            if s not in target:
                target.append(s)
    tv = {}
    if target:
        iv = np.array([1 / max(v["vol63"][ix[s]], 0.05) if fin(v["vol63"][ix[s]]) else 1 / 0.4 for s in target])
        iv = np.minimum(iv / iv.sum(), 2.0 / TOP_K)
        iv = iv / iv.sum() * min(1.0, len(target) / TOP_K) if len(target) < TOP_K else iv / iv.sum()
        tv = {s: equity * float(x) for s, x in zip(target, iv)}
    safe = GOLD if v["gold_safe_ok"] else LIQUID
    spare = 0.0 if on else max(0.0, equity * SAFE_FRAC - sum(tv.values()))
    tv[safe] = tv.get(safe, 0.0) + spare
    for s, h in hold.items():
        if s in sells or s in pending:
            continue
        c = cl(s)
        cur = h["qty"] * c if fin(c) else 0.0
        want = tv.get(s, 0.0)
        if want <= 0:
            sells[s] = [h["qty"], ("RISKON" if s in SAFE_SET else "RANK") if on else
                        ("SAFE" if s in SAFE_SET else "RISKOFF")]
        elif cur > want * BAND_HI and fin(c):
            q = int((cur - want) // c)
            if q >= 1:
                sells[s] = [q, "TRIM"]
        elif cur < want * BAND_LO and fin(c):
            q = int((want - cur) // c)
            if q >= 1:
                buys[s] = [q, "TOPUP"]
    if book["cash"] < 0:          # only after a month-end transfer: trim anything above target to repay
        for s, h in hold.items():
            c = cl(s)
            if s in sells or s in buys or s in pending or not fin(c):
                continue
            over = h["qty"] * c - tv.get(s, 0.0)
            if over > 0:
                sells[s] = [min(h["qty"], int(math.ceil(over / c))), "CASH"]
    for s, want in tv.items():
        if s not in hold and want > 0:
            c = cl(s)
            if fin(c) and c > 0:
                q = int(want // (c * (1 + SLIPPAGE)))
                if q >= 1:
                    buys[s] = [q, "NEW" if s not in SAFE_SET else "SAFE"]
    book["blocked"] = sorted(blocked)
    return ([_order(book, s, "SELL", q, w) for s, (q, w) in sells.items()]
            + [_order(book, s, "BUY", q, w) for s, (q, w) in buys.items()])


def gold_decide(book: dict, v: dict, idle_to_liquid: bool | None = None) -> list:
    """Gold-trend sleeve (research/sleeves.gold_sleeve): all in GOLDBEES while it closes above its 200-day
    average, else out (into LIQUIDBEES when idle_to_liquid, default GOLD_IDLE_TO_LIQUID, else cash)."""
    if idle_to_liquid is None:
        idle_to_liquid = GOLD_IDLE_TO_LIQUID
    want_gold = v["gold_up"]
    has = [s for s, h in book["hold"].items() if h["qty"] > 0]
    out = []
    if want_gold and GOLD not in has:
        out = [_order(book, s, "SELL", book["hold"][s]["qty"], "GOLDON") for s in has]
        out.append(_order(book, GOLD, "BUY", 0, "GOLDON", buy_all=True))
    elif not want_gold and GOLD in has:
        out = [_order(book, GOLD, "SELL", book["hold"][GOLD]["qty"], "GOLDOFF")]
        if idle_to_liquid:
            out.append(_order(book, LIQUID, "BUY", 0, "PARK", buy_all=True))
    elif not want_gold and idle_to_liquid and not has:
        out = [_order(book, LIQUID, "BUY", 0, "PARK", buy_all=True)]
    return out


def mix_transfer(books: list, v: dict, mode: str | None = None) -> dict:
    """Month end: reset the sleeves to MOM_WEIGHT / GOLD_WEIGHT of the total, as research/mom5.mix does by
    rescaling the sleeve curves. Each book's cash ledger moves by (its target - its equity); the tranches share
    the momentum target in proportion to their equity. Returns {book name: k}, the factor by which the book's
    holdings should scale ('rescale': orders from mix_orders) or 1 ('cash': the money is settled at each
    tranche's own rebalance, and the gold book trades its ETF)."""
    mode = mode or MIX_MODE
    moms = [b for b in books if b["kind"] == "mom"]
    g = next(b for b in books if b["kind"] == "gold")
    em = sum(book_equity(b) for b in moms)
    eg = book_equity(g)
    if em <= 0 or eg <= 0:
        return {}
    tot = em + eg
    ks = {}
    for b in books:
        e = book_equity(b)
        target = (MOM_WEIGHT * tot * e / em) if b["kind"] == "mom" else GOLD_WEIGHT * tot
        b["cash"] += target - e
        ks[b["name"]] = target / e if (mode == "rescale" or b["kind"] == "gold") else 1.0
    return ks


def mix_orders(book: dict, v: dict, k: float, skip=frozenset()) -> list:
    """Orders that scale a book's holdings by k (the month-end reset), skipping symbols already being traded.
    Slices smaller than MIX_MIN_ORDER_RS are left alone: a later rebalance absorbs them."""
    out = []
    for s, h in book["hold"].items():
        if s in skip:
            continue
        j = v["ix"].get(s)
        c = float(v["close_ff"][j]) if j is not None else h["mark"]
        if not (fin(c) and c > 0):
            continue
        dq = h["qty"] * (k - 1.0)
        if dq >= 1 and dq * c >= MIX_MIN_ORDER_RS:
            out.append(_order(book, s, "BUY", int(dq + 1e-6), "MIX"))
        elif dq <= -1 and -dq * c >= MIX_MIN_ORDER_RS:
            out.append(_order(book, s, "SELL", min(h["qty"], int(round(-dq))), "MIX"))
    return out


def decide_all(books: list, v: dict, isreb: dict, month_end: bool, pending: dict | None = None) -> list:
    """One session's decisions for all four books: month-end reset of the sleeves (cash first, so rebalances
    size on the reset equity), tranche decisions, the gold sleeve, then the reset's own orders for holdings
    no other order touches. Sells are executed before buys whatever the order of this list."""
    pending = pending or {}
    ks = mix_transfer(books, v) if month_end else {}
    out = []
    for b in books:
        if b["kind"] == "mom":
            out += tranche_decide(b, v, isreb.get(b["name"], False), pending.get(b["name"], frozenset()))
        else:
            out += gold_decide(b, v)
    for b in books:
        k = ks.get(b["name"], 1.0)
        if abs(k - 1.0) > 1e-9:
            busy = {o["sym"] for o in out if o["book"] == b["name"]} | set(pending.get(b["name"], ()))
            if b["kind"] == "gold" and busy:
                continue                         # switching between gold and the liquid fund: buy_all absorbs it
            out += mix_orders(b, v, k, busy)
    return out


def buy_qty(order: dict, cash: float, fpx: float, reserve: float = BROKERAGE_RS * 1.2) -> int:
    """Shares a buy can take at fill price fpx from this book's cash (research/mom2.sim, sleeves.gold_sleeve)."""
    if order.get("buy_all"):
        return max(0, int((cash - 30) // (fpx * 1.0012)))
    return max(0, int(min(order["qty"], (cash - reserve) // (fpx * 1.0012))))


def symbol_cap_qty(books: list, sym: str, fpx: float) -> int:
    """MAX_SYMBOL_FRAC: shares of a stock that can still be added across all books."""
    if sym in SAFE_SET or fpx <= 0:
        return 10 ** 9
    total = sum(book_equity(b) for b in books)
    held = sum(b["hold"][sym]["qty"] * fpx for b in books if sym in b["hold"])
    return max(0, int((MAX_SYMBOL_FRAC * total - held) // fpx))


def apply_buy(book: dict, sym: str, q: int, fpx: float, ch: float, day: str, ts: str, reason: str, seq: int) -> None:
    cost = q * fpx + ch
    book["cash"] -= cost
    h = book["hold"].get(sym)
    if h:
        h["avg_px"] = (h["avg_px"] * h["qty"] + fpx * q) / (h["qty"] + q)
        h["qty"] += q
        h["basis"] += cost
    else:
        book["hold"][sym] = {"qty": int(q), "basis": cost, "avg_px": fpx, "entry_day": day, "entry_ts": ts,
                             "peak": 0.0, "mark": fpx, "seq": seq, "why": reason}


def apply_sell(book: dict, sym: str, q: int, fpx: float, ch: float) -> dict:
    """Book a sell; returns the closed-trade record (basis includes the buy charges)."""
    h = book["hold"][sym]
    q = min(q, h["qty"])
    turn = q * fpx
    proceeds = turn - ch
    basis = h["basis"] * q / h["qty"]
    book["cash"] += proceeds
    net = proceeds - basis
    gross = (fpx - h["avg_px"]) * q
    part = h.get("parts", 0)
    h["parts"] = part + 1
    rec = {"part": part, "sym": sym, "book": book["name"], "qty": q, "entry_px": h["avg_px"], "exit_px": fpx, "gross": gross,
           "charges": gross - net, "net": net, "entry_ts": h["entry_ts"], "entry_day": h["entry_day"],
           "peak_pct": 100 * (h["peak"] / h["avg_px"] - 1) if h["peak"] > 0 else 0.0, "seq": h["seq"]}
    h["qty"] -= q
    h["basis"] -= basis
    if h["qty"] <= 0:
        del book["hold"][sym]
    return rec


def paper_execute(books: list, orders: list, open_px, day: str, ts: str, slip: float = SLIPPAGE,
                  brk_fn=brokerage, seq0: int = 0, reserve: float = BROKERAGE_RS * 1.2,
                  use_cap: bool = True) -> tuple[list, list, int]:
    """Fills at the open (paper, and the replay): all sells, then buys within each book's cash, in order.
    open_px(sym) gives the session's open (NaN if it did not trade). A sell that cannot fill is returned
    for a retry; a buy that cannot fill is dropped (as the backtest). Returns (trades, retry, seq)."""
    by = {b["name"]: b for b in books}
    trades, retry, seq = [], [], seq0
    for o in orders:
        if o["side"] != "SELL":
            continue
        b = by[o["book"]]
        if o["sym"] not in b["hold"]:
            continue
        px = open_px(o["sym"])
        if not fin(px):
            o["tries"] = o.get("tries", 0) + 1
            if o["tries"] < SELL_RETRY_DAYS:
                retry.append(o)
                continue
            px = b["hold"][o["sym"]]["mark"]                # gone: out at the last price
        q = min(o["qty"], b["hold"][o["sym"]]["qty"])
        fpx = px * (1 - slip)
        rec = apply_sell(b, o["sym"], q, fpx, charges(q * fpx, True, brk_fn(q * fpx)))
        rec["reason"], rec["exit_ts"] = o["reason"], ts
        trades.append(rec)
    for o in orders:
        if o["side"] != "BUY":
            continue
        b = by[o["book"]]
        px = open_px(o["sym"])
        if not fin(px) or px <= 0:
            continue
        fpx = px * (1 + slip)
        q = buy_qty(o, b["cash"], fpx, reserve)
        if use_cap:
            q = min(q, symbol_cap_qty(books, o["sym"], fpx))
        if q < 1:
            continue
        seq += 1
        apply_buy(b, o["sym"], q, fpx, charges(q * fpx, False, brk_fn(q * fpx)), day, ts, o["reason"], seq)
    return trades, retry, seq


def entry_blocked(st: dict, halted_by_desk: bool, now: datetime) -> str:
    """Why no new BUY is allowed now ('' = allowed). Sells are never blocked."""
    t = hhmm(now)
    eq, peak = st.get("equity", 0.0), st.get("peak_equity", 0.0)
    if halted_by_desk:
        return "entries halted from the desk"
    if not (ENTRY_START <= t < ENTRY_CUTOFF):
        return "outside the entry window"
    if st.get("orders_today", 0) >= MAX_ORDERS_DAY:
        return "max orders for the day"
    if st.get("day_start_equity") and eq - st["day_start_equity"] <= -DAILY_LOSS_LIMIT_PCT * st["day_start_equity"]:
        return "DAILY KILL: daily loss limit reached"
    if st.get("week_start_equity") and eq - st["week_start_equity"] <= -WEEKLY_LOSS_LIMIT_PCT * st["week_start_equity"]:
        return "WEEKLY KILL: weekly loss limit reached"
    if st.get("sit_out_day") and st.get("sit_out_day") == st.get("day"):
        return f"{CONSEC_LOSS_HALT} losing sessions in a row, pausing new buys today"
    if peak and eq < peak * (1 - MAX_DRAWDOWN_STOP):
        return "MAX DRAWDOWN halt breached"
    return ""


def losing_streak(session_pnl: dict) -> int:
    """Sessions in a row (latest first) whose sells lost money in total; sessions without sells don't count."""
    n = 0
    for d in sorted(session_pnl, reverse=True):
        if session_pnl[d] < 0:
            n += 1
        else:
            break
    return n


def hard_stop_hit(h: dict, ltp: float) -> bool:
    return h["peak"] > 0 and fin(ltp) and ltp < h["peak"] * (1 - HARD_STOP_FRAC)


def price_sane(px: float, ref: float) -> bool:
    return fin(px) and px > 0 and (not fin(ref) or ref <= 0 or abs(px / ref - 1) <= PRICE_SANITY)


# ═══════════════════════════════════════════════════════════════════════════
# >>> DATA: NSE bhavcopy, cached beside the program
# ═══════════════════════════════════════════════════════════════════════════
NSE_HEADERS = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                             "Chrome/124.0 Safari/537.36", "Accept": "*/*", "Referer": "https://www.nseindia.com/"}


def parse_bhavcopy(raw: bytes) -> pd.DataFrame:
    """NSE CM bhavcopy (zip or csv bytes) -> EQ series rows: sym, open, high, low, close, prevclose, volume."""
    if raw[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            name = next(n for n in z.namelist() if n.lower().endswith(".csv"))
            raw = z.read(name)
    df = pd.read_csv(io.BytesIO(raw), dtype=str)
    df.columns = [c.strip() for c in df.columns]
    if "TckrSymb" in df.columns:
        m = {"TckrSymb": "sym", "SctySrs": "series", "OpnPric": "open", "HghPric": "high", "LwPric": "low",
             "ClsPric": "close", "PrvsClsgPric": "prevclose", "TtlTradgVol": "volume", "ISIN": "isin"}
    else:
        m = {"SYMBOL": "sym", "SERIES": "series", "OPEN": "open", "HIGH": "high", "LOW": "low", "CLOSE": "close",
             "PREVCLOSE": "prevclose", "TOTTRDQTY": "volume", "ISIN": "isin"}
    m = {k: v for k, v in m.items() if k in df.columns}
    df = df[list(m)].rename(columns=m)
    for c in ("sym", "series", "isin"):
        if c in df.columns:
            df[c] = df[c].str.strip()
    df = df[df.series == "EQ"].drop(columns="series")
    for c in ("open", "high", "low", "close", "prevclose", "volume"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df[(df.close > 0) & (df.open > 0)]
    return df.drop_duplicates("sym", keep="last").reset_index(drop=True)


class DataStore:
    """Daily bhavcopy files in DATA_DIR (one gzip CSV per session) and a calendar of which days were checked."""

    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.cal_path = root / "calendar.json"
        try:
            cal = json.loads(self.cal_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cal = {}
        self.trading = set(cal.get("trading", []))
        self.closed = set(cal.get("closed", []))
        self.partial = set(cal.get("partial", []))
        self.progress = ""
        self.renames: dict[str, str] = {}
        self.last_error = ""

    def save_cal(self) -> None:
        write_json_atomic(self.cal_path, {"trading": sorted(self.trading), "closed": sorted(self.closed),
                                          "partial": sorted(self.partial)})

    def path(self, d: str) -> Path:
        return self.root / f"bhav_{d.replace('-', '')}.csv.gz"

    def put(self, d: str, df: pd.DataFrame, partial: bool = False) -> None:
        tmp = self.path(d).with_suffix(".tmp")
        df.to_csv(tmp, index=False, compression="gzip")
        os.replace(tmp, self.path(d))
        self.trading.add(d)
        self.closed.discard(d)
        (self.partial.add if partial else self.partial.discard)(d)

    def fetch_nse(self, d: date) -> str:
        """'ok', 'closed' (no file: holiday / weekend) or 'error'."""
        import requests
        urls = [NSE_URL.format(d=d)]
        if d < date(2024, 7, 8):
            urls.append(NSE_OLD_URL.format(d=d, mon=d.strftime("%b").upper()))
        status = "closed"
        weekend = d.weekday() >= 5
        for u in urls:
            try:
                r = requests.get(u, headers=NSE_HEADERS, timeout=15)
            except Exception as e:  # noqa: BLE001  (network errors: summarised, never the full response)
                self.progress = f"network error {type(e).__name__}"
                self.last_error = f"network error {type(e).__name__}"
                return "error"
            if r.status_code == 200 and r.content[:2] == b"PK":
                try:
                    df = parse_bhavcopy(r.content)
                except Exception as e:  # noqa: BLE001
                    log(f"WARNING: bhavcopy {d} unreadable ({type(e).__name__})")
                    return "error"
                if len(df) < 100:
                    return "error"
                self.put(d.isoformat(), df)
                return "ok"
            if r.status_code != 404 and not weekend:
                status = "error"
                self.last_error = f"NSE answered HTTP {r.status_code}"          # 403 / 5xx / an HTML page: NSE refused us, not a holiday
        return status

    def ensure(self, today: date, stop=lambda: False, max_new: int = 600) -> bool:
        """Check every calendar day from the start of the window to yesterday. True when complete."""
        start = today - timedelta(days=int(HISTORY_DAYS * 1.47) + 10)
        days = [start + timedelta(days=i) for i in range((today - start).days)]
        todo = [d for d in days if d.isoformat() not in self.trading and d.isoformat() not in self.closed]
        todo += [date.fromisoformat(x) for x in sorted(self.partial) if date.fromisoformat(x) < today]
        errors = 0
        for k, d in enumerate(todo[:max_new]):
            if stop():
                break
            self.progress = f"downloading NSE history {k + 1}/{len(todo)}"
            res = self.fetch_nse(d)
            if res == "closed" and d.isoformat() not in self.partial:
                self.closed.add(d.isoformat())
            elif res == "error":
                errors += 1
                if errors >= 8:
                    break
            if k % 20 == 19:
                self.save_cal()
            time.sleep(0.25)
        self.save_cal()
        self.progress = ""
        missing = [d for d in days if d.isoformat() not in self.trading and d.isoformat() not in self.closed]
        return not missing

    def missing_days(self, today: date) -> list[str]:
        start = today - timedelta(days=int(HISTORY_DAYS * 1.47) + 10)
        return [(start + timedelta(days=i)).isoformat() for i in range((today - start).days)
                if (start + timedelta(days=i)).isoformat() not in self.trading | self.closed]

    def sessions(self, before: date) -> list[str]:
        return sorted(d for d in self.trading if d < before.isoformat())[-HISTORY_DAYS:]

    def load(self, days: list[str]):
        frames = []
        for d in days:
            try:
                df = pd.read_csv(self.path(d), compression="gzip")
            except OSError:
                continue
            df["date"] = d
            frames.append(df)
        b = pd.concat(frames, ignore_index=True)
        renames = {}
        if "isin" in b.columns:
            # a renamed company keeps its ISIN: file its older rows under today's symbol (ANGELBRKG -> ANGELONE)
            last = b.dropna(subset=["isin"]).sort_values("date").drop_duplicates("isin", keep="last")
            cur = dict(zip(last["isin"], last["sym"]))
            new = b["isin"].map(cur)
            moved = new.notna() & (new != b.sym)
            renames = dict(zip(b.sym[moved], new[moved]))
            renames = {o: n for o, n in renames.items() if o not in set(last.sym)}
            b.loc[moved & b.sym.isin(list(renames)), "sym"] = b.sym.map(renames)
            b = b.drop_duplicates(["date", "sym"], keep="last")
        self.renames = renames
        dates = sorted(b.date.unique())
        syms = sorted(b.sym.unique())
        arr = {}
        for k in ("open", "high", "low", "close", "volume", "prevclose"):
            p = b.pivot_table(index="date", columns="sym", values=k, aggfunc="last")
            arr[k] = p.reindex(index=dates, columns=syms).to_numpy(float)
        return [pd.Timestamp(d) for d in dates], syms, arr


# ═══════════════════════════════════════════════════════════════════════════
# >>> BROKER: paper simulates fills at real prices; live talks to Angel
# ═══════════════════════════════════════════════════════════════════════════
def _quiet_smartapi() -> None:
    """SmartAPI logs request headers (API key, session token) on errors, to stderr and to logs/<date>/app.log.
    Silence it: nothing from the library may reach the Journal or a file."""
    for name in ("SmartApi", "SmartApi.smartConnect", "logzero_default", "logzero"):
        lg = logging.getLogger(name)
        lg.setLevel(logging.CRITICAL + 10)
        lg.handlers[:] = [logging.NullHandler()]
        lg.propagate = False
    try:
        import logzero
        logzero.logfile(None)
        logzero.loglevel(logging.CRITICAL + 10)
        logzero.logger.handlers[:] = [logging.NullHandler()]
        logzero.logger.propagate = False
    except Exception:  # noqa: BLE001
        pass


def _short(e: Exception) -> str:
    """One-line summary of an API error, without request details."""
    msg = str(e).split("\n")[0]
    msg = re.sub(r"(?i)(bearer\s+)\S+", r"\1***", msg)
    return f"{type(e).__name__}: {msg[:120]}"


class Broker:
    def __init__(self, mode: str):
        self.mode = mode
        self.api = None
        self.tokens: dict[str, str] = {}
        self.calls = 0

    # -- session ------------------------------------------------------------
    def login(self) -> None:
        if self.mode != "live":
            log("paper mode: no orders will be sent to Angel")
        need = ["ANGEL_API_KEY", "ANGEL_CLIENT_ID", "ANGEL_PASSWORD", "ANGEL_TOTP_SECRET", "ANGEL_PUBLIC_IP"]
        missing = [k for k in need if not os.environ.get(k)]
        if missing:
            if self.mode == "live":
                log(f"Refusing to start: {', '.join(missing)} missing from the server's settings")
                sys.exit(2)
            log("WARNING: no Angel credentials, so paper fills wait for the next bhavcopy (fills at the open)")
            return
        try:
            _quiet_smartapi()
            from SmartApi import SmartConnect
            import pyotp
            _quiet_smartapi()
            api = SmartConnect(api_key=os.environ["ANGEL_API_KEY"])
            _quiet_smartapi()
            api.clientPublicIp = os.environ["ANGEL_PUBLIC_IP"]   # the library otherwise sends a fixed address
            res = api.generateSession(os.environ["ANGEL_CLIENT_ID"], os.environ["ANGEL_PASSWORD"],
                                      pyotp.TOTP(os.environ["ANGEL_TOTP_SECRET"]).now())
            if not (isinstance(res, dict) and res.get("status")):
                raise RuntimeError(str((res or {}).get("message", "login refused"))[:80])
            self.api = api
            log("logged in to Angel")
        except Exception as e:  # noqa: BLE001
            if self.mode == "live":
                log(f"Refusing to start: Angel login failed ({_short(e)})")
                sys.exit(2)
            log(f"WARNING: Angel login failed ({_short(e)}); paper fills wait for the next bhavcopy")
            self.api = None

    def _call(self, fn, *a):
        self.calls += 1
        try:
            return fn(*a)
        except Exception as e:  # noqa: BLE001
            log(f"WARNING: Angel {getattr(fn, '__name__', 'call')} failed ({_short(e)})")
            return None

    def load_tokens(self, cache: Path) -> None:
        """NSE -EQ symbol tokens from Angel's scrip master, cached for the day."""
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            if data.get("day") == now_ist().date().isoformat():
                self.tokens = data["tokens"]
                return
        except (OSError, ValueError, KeyError):
            pass
        try:
            import requests
            r = requests.get(SCRIP_MASTER_URL, timeout=60)
            tok = {x["symbol"][:-3]: str(x["token"]) for x in r.json()
                   if x.get("exch_seg") == "NSE" and str(x.get("symbol", "")).endswith("-EQ")}
            if len(tok) > 500:
                self.tokens = tok
                write_json_atomic(cache, {"day": now_ist().date().isoformat(), "tokens": tok})
                return
        except Exception as e:  # noqa: BLE001
            log(f"WARNING: scrip master download failed ({_short(e)})")
        try:
            self.tokens = json.loads(cache.read_text(encoding="utf-8"))["tokens"]
            log("WARNING: using an older scrip master")
        except (OSError, ValueError, KeyError):
            pass

    # -- market data --------------------------------------------------------
    def quotes(self, syms) -> dict:
        """sym -> {'ltp', 'open', 'close' (previous), 'volume'} for symbols traded today; {} without a session."""
        if self.api is None:
            return {}
        out, toks = {}, {self.tokens[s]: s for s in syms if s in self.tokens}
        keys = list(toks)
        for i in range(0, len(keys), 50):
            res = self._call(self.api.getMarketData, "FULL", {"NSE": keys[i:i + 50]})
            for x in ((res or {}).get("data") or {}).get("fetched", []) or []:
                s = toks.get(str(x.get("symbolToken")))
                if s:
                    out[s] = {"ltp": float(x.get("ltp") or 0), "open": float(x.get("open") or 0),
                              "close": float(x.get("close") or 0), "volume": float(x.get("tradeVolume") or 0)}
            time.sleep(0.12)
        return out

    def day_candles(self, syms, d: str) -> pd.DataFrame:
        """Fallback when NSE is unreachable: session d's daily candle per symbol (about 3 calls a second)."""
        rows = []
        for s in syms:
            if s not in self.tokens or self.api is None:
                continue
            res = self._call(self.api.getCandleData, {"exchange": "NSE", "symboltoken": self.tokens[s],
                                                      "interval": "ONE_DAY", "fromdate": f"{d} 09:00",
                                                      "todate": f"{d} 15:35"})
            for c in (res or {}).get("data") or []:
                if str(c[0])[:10] == d:
                    rows.append({"sym": s, "open": c[1], "high": c[2], "low": c[3], "close": c[4],
                                 "prevclose": np.nan, "volume": c[5]})
            time.sleep(0.36)
        return pd.DataFrame(rows)

    # -- account ------------------------------------------------------------
    def funds(self) -> float | None:
        if self.mode != "live" or self.api is None:
            return None
        res = self._call(self.api.rmsLimit)
        try:
            return float((res or {}).get("data", {}).get("net"))
        except (TypeError, ValueError):
            return None

    def holdings(self) -> dict | None:
        """sym -> quantity in the demat (incl. T1), or None if Angel could not be read."""
        if self.mode != "live" or self.api is None:
            return None
        res = self._call(self.api.holding)
        if not isinstance(res, dict) or not res.get("status"):
            return None
        out = {}
        for x in res.get("data") or []:
            s = str(x.get("tradingsymbol", ""))
            if s.endswith("-EQ"):
                q = max(int(float(x.get("quantity") or 0)),
                        int(float(x.get("realisedquantity") or 0)) + int(float(x.get("t1quantity") or 0)))
                out[s[:-3]] = out.get(s[:-3], 0) + q
        return out

    # -- orders (live only) -------------------------------------------------
    def place(self, sym: str, side: str, qty: int) -> str | None:
        if self.mode != "live":
            raise RuntimeError("paper mode never places orders")
        if sym not in self.tokens:
            log(f"ORDER FAILED: no Angel token for {sym}")
            return None
        params = {"variety": "NORMAL", "tradingsymbol": f"{sym}-EQ", "symboltoken": self.tokens[sym],
                  "transactiontype": side, "exchange": "NSE", "ordertype": "MARKET", "producttype": "DELIVERY",
                  "duration": "DAY", "price": "0", "squareoff": "0", "stoploss": "0", "quantity": str(int(qty))}
        oid = self._call(self.api.placeOrder, params)
        if not oid:
            log(f"ORDER FAILED: {side} {sym} x{qty} not accepted by Angel")
            return None
        log(f"{side} {sym} x{qty} order placed, order id {oid}")
        return str(oid)

    def order_states(self) -> dict:
        """order id -> (status, filled qty, average price, reason text)."""
        res = self._call(self.api.orderBook) if self.api else None
        out = {}
        for x in (res or {}).get("data") or []:
            out[str(x.get("orderid"))] = (str(x.get("status", "")).lower(), int(float(x.get("filledshares") or 0)),
                                         float(x.get("averageprice") or 0), str(x.get("text", ""))[:120])
        return out

    def cancel(self, oid: str) -> None:
        if self.api is not None and self.mode == "live":
            self._call(self.api.cancelOrder, oid, "NORMAL")


# ═══════════════════════════════════════════════════════════════════════════
# plumbing the desk expects
# ═══════════════════════════════════════════════════════════════════════════
def write_json_atomic(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, path)


def new_state(capital: float) -> dict:
    t = capital * MOM_WEIGHT / len(TRANCHE_OFFSETS)
    books = [new_book(f"T{i + 1}", "mom", t, off) for i, off in enumerate(TRANCHE_OFFSETS)]
    for b in books:
        b["reb_due"] = True          # a new account invests at its first decision
    books.append(new_book("G", "gold", capital * GOLD_WEIGHT))
    return {"version": VERSION, "capital": capital, "books": books, "queue": [], "day": "", "week": "",
            "equity": capital, "peak_equity": capital, "day_start_equity": capital, "week_start_equity": capital,
            "realised_today": 0.0, "realised_week": 0.0, "orders_today": 0, "fills_today": 0,
            "consec_losses": 0, "sit_out_day": "", "handled_exit_ids": [], "seq": 0,
            "last_data_day": "", "last_decided_day": "", "mixed_for": "", "reconciled_day": ""}


def load_state() -> dict | None:
    try:
        st = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        return st if isinstance(st, dict) and st.get("books") else None
    except (OSError, ValueError):
        return None


def save_state(st: dict) -> None:
    write_json_atomic(STATE_FILE, st)


def new_day(st: dict, today: datetime) -> None:
    d, w = today.date().isoformat(), f"{today.isocalendar()[0]}-W{today.isocalendar()[1]:02d}"
    if st["day"] != d:
        st["day"], st["orders_today"], st["fills_today"], st["realised_today"] = d, 0, 0, 0.0
        if st.get("sit_out_next"):
            st["sit_out_day"], st["sit_out_next"] = d, False
        st["day_start_equity"] = st["equity"]
    if st["week"] != w:
        st["week"], st["realised_week"], st["week_start_equity"] = w, 0.0, st["equity"]


def control_state(seen_ids: list[str], now_epoch: float | None = None) -> dict:
    """The desk's control file: {'halt': bool, 'exit_now_id': str | None}. Missing/bad file = allow."""
    now_epoch = time.time() if now_epoch is None else now_epoch
    try:
        data = json.loads(CONTROL_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    out = {"halt": data.get("entries") == "halt", "exit_now_id": None}
    ex = data.get("exit_now")
    if isinstance(ex, dict) and ex.get("id") and str(ex["id"]) not in seen_ids:
        try:
            fresh = now_epoch - float(ex.get("ts")) <= CONTROL_MAX_AGE_SEC
        except (TypeError, ValueError):
            fresh = False
        if fresh:
            out["exit_now_id"] = str(ex["id"])
    return out


def phase(st: dict, now: datetime, halted: bool) -> str:
    t = hhmm(now)
    if t < "09:00" or t >= "15:30" or now.weekday() >= 5:
        return "MARKET CLOSED"
    if t < MARKET_OPEN:
        return "PRE-ENTRY WINDOW"
    if halted:
        return "HALTED"
    if any(b["hold"] for b in st["books"]):
        return "IN POSITION"
    if t >= ENTRY_CUTOFF:
        return "ENTRY WINDOW CLOSED"
    return "SCANNING"


def holdings_summary(st: dict, ltp: dict) -> dict | None:
    rows = []
    for b in st["books"]:
        for s, h in b["hold"].items():
            px = ltp.get(s) or h["mark"]
            rows.append({"book": b["name"], "tsym": s, "qty": h["qty"], "entry": round(h["avg_px"], 2),
                         "ltp": round(px, 2), "value": round(h["qty"] * px, 2),
                         "peak_close": round(h["peak"], 2),
                         "stop_price": round(h["peak"] * (1 - TRAIL_STOP), 2) if h["peak"] > 0 else None,
                         "opened_ts": h["entry_ts"]})
    if not rows:
        return None
    cost = sum(r["qty"] * r["entry"] for r in rows)
    val = sum(r["value"] for r in rows)
    return {"right": "EQ", "strike": 0, "expiry": "", "tsym": f"{len(rows)} holdings", "lots": len(rows),
            "qty": sum(r["qty"] for r in rows), "entry": round(cost, 2), "live_premium": round(val, 2),
            "peak_pct": None, "trail_pct": TRAIL_STOP * 100, "stop_price": None,
            "opened_ts": min(r["opened_ts"] for r in rows), "holdings": rows}


def slip_bps(side: str, fill: float, ref: float) -> float:
    """Fill against a reference price, in basis points; positive = worse than the reference."""
    if not (fin(fill) and fin(ref) and ref > 0):
        return NAN
    return (fill / ref - 1) * 1e4 * (1 if side == "BUY" else -1)


def slippage_summary(st: dict) -> dict | None:
    """Live fills against the session's official open (the price the backtest assumes, plus 10 bps)."""
    s = st.get("slip") or {}
    n = s.get("n", 0)
    return {"fills": n, "avg_bps": round(s["sum"] / n, 1), "assumed_bps": SLIPPAGE * 1e4} if n else None


def build_status(st: dict, now: datetime, *, halted=False, ltp=None, money=None, note="", signal_view="",
                 breadth=None, state="RUNNING", reason="") -> dict:
    if state == "STOPPED":
        return {"ts": now.isoformat(timespec="seconds"), "pid": os.getpid(), "state": "STOPPED",
                "reason": reason, "version": VERSION}
    eq = (money or {}).get("equity", st["equity"])
    peak = st["peak_equity"]
    return {
        "ts": now.isoformat(timespec="seconds"), "pid": os.getpid(), "version": VERSION, "state": "RUNNING",
        "phase": phase(st, now, halted), "market_open": now.weekday() < 5 and "09:15" <= hhmm(now) < "15:30",
        "entry_window": {"start": ENTRY_START, "cutoff": ENTRY_CUTOFF, "force_close": None},
        "equity": round(eq, 2), "book_equity": round(st["equity"], 2),
        "day_pnl": round(st["equity"] - st["day_start_equity"], 2), "peak_equity": round(peak, 2),
        "drawdown_pct": round(100 * (st["equity"] / peak - 1), 2) if peak else 0.0,
        "realised_today": round(st["realised_today"], 2), "realised_week": round(st["realised_week"], 2),
        "spot": None, "signal": signal_view, "breadth": breadth, "halted": halted,
        "trades_today": st["fills_today"], "max_trades": MAX_ORDERS_DAY, "consec_losses": st["consec_losses"],
        "guards": {"daily_kill": round(DAILY_LOSS_LIMIT_PCT * st["day_start_equity"], 2),
                   "weekly_kill": round(WEEKLY_LOSS_LIMIT_PCT * st["week_start_equity"], 2),
                   "streak_halt": CONSEC_LOSS_HALT, "dd_halt_pct": MAX_DRAWDOWN_STOP * 100,
                   "max_symbol_frac": MAX_SYMBOL_FRAC, "hard_stop_pct": HARD_STOP_FRAC * 100,
                   "trail_stop_pct": TRAIL_STOP * 100, "max_orders": MAX_ORDERS_DAY},
        "books": {b["name"]: {"cash": round(b["cash"], 2), "equity": round(book_equity(b), 2),
                              "holdings": len(b["hold"])} for b in st["books"]},
        "queued_orders": len(st["queue"]), "last_data_day": st["last_data_day"], "note": note,
        "slippage": slippage_summary(st),
        "position": holdings_summary(st, ltp or {}),
        "money": money,
    }


def append_trade(mode: str, row: dict) -> None:
    path = trades_file(mode)
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=TRADE_FIELDS)
        if new:
            w.writeheader()
        w.writerow({k: row.get(k, "") for k in TRADE_FIELDS})


def trade_row(rec: dict, exit_ts: datetime, equity: float) -> dict:
    """Closed trade -> trades CSV row. 'strike' carries the holding's unique number, so the desk's
    de-duplication key (entry_ts, right, strike, mode) never merges two trades."""
    try:
        opened = datetime.fromisoformat(rec["entry_ts"])
    except (TypeError, ValueError):
        opened = exit_ts
    return {"entry_ts": opened.strftime("%Y-%m-%d %H:%M:%S"), "exit_ts": exit_ts.strftime("%Y-%m-%d %H:%M:%S"),
            "view": f"{rec['book']} {'gold trend' if rec['book'] == 'G' else 'momentum'}",
            "right": "ETF" if rec["sym"] in SAFE_SET or rec["sym"] == INDEX_ETF else "EQ",
            "strike": rec["seq"] * 1000 + rec.get("part", 0), "expiry": "", "tsym": rec["sym"], "lots": rec["qty"],
            "qty": rec["qty"], "entry_prem": round(rec["entry_px"], 2), "exit_prem": round(rec["exit_px"], 2),
            "spot_entry": "", "spot_exit": "", "peak_pct": round(rec["peak_pct"], 2), "gross": round(rec["gross"], 2),
            "charges": round(rec["charges"], 2), "net": round(rec["net"], 2), "reason": rec["reason"],
            "hold_min": round((exit_ts - opened).total_seconds() / 60, 1), "equity": round(equity, 2)}


STOP_REQUESTED = False


def _on_sigint(signum, frame) -> None:
    global STOP_REQUESTED
    STOP_REQUESTED = True


def startup_block(mode: str, capital: float) -> None:
    for line in (f"version    : {VERSION}", f"mode       : {mode}",
                 f"capital    : Rs {capital:,.0f} ({MOM_WEIGHT:.0%} momentum in {len(TRANCHE_OFFSETS)} tranches, {GOLD_WEIGHT:.0%} gold trend)",
                 f"universe   : top {UNIVERSE_N} NSE stocks by 60-day median traded value, price >= Rs {MIN_PRICE:.0f}, "
                 f"above {TREND_SMA}-day average, ETFs excluded",
                 f"selection  : {TOP_K} per tranche by {SCORE_LOOKBACK}-day return skipping {SCORE_SKIP} / volatility, "
                 f"kept while in top {int(round(TOP_K * BUFFER))}, inverse-volatility weights",
                 f"rebalance  : {'/'.join(f'T{i + 1}' for i in range(len(TRANCHE_OFFSETS)))} on trading days {', '.join(str(o + 1) for o in TRANCHE_OFFSETS)} of the month; "
                 f"sleeves reset to {MOM_WEIGHT:.0%}/{GOLD_WEIGHT:.0%} at month end",
                 f"exits      : close < {1 - TRAIL_STOP:.0%} of highest close, close < {EXIT_SMA}-day average, "
                 f"breadth < {BREADTH_ON:.0%} " + ("(daily)" if REGIME_DAILY else "(at the tranche's rebalance only)"),
                 f"risk-off   : {SAFE_FRAC:.0%} to {GOLD} if above its {TREND_SMA}-day average, else {LIQUID}",
                 f"orders     : at the open from {ENTRY_START} (late restarts until {ENTRY_CUTOFF}), market, delivery",
                 "overnight  : holdings are kept; SIGINT cancels unfilled orders and does not sell",
                 f"hard stop  : intraday sell {HARD_STOP_FRAC:.0%} below the highest close",
                 f"daily kill : {DAILY_LOSS_LIMIT_PCT:.0%} of the book · weekly kill : {WEEKLY_LOSS_LIMIT_PCT:.0%}",
                 f"drawdown halt -{MAX_DRAWDOWN_STOP:.0%} (no new buys)",
                 f"streak halt: {CONSEC_LOSS_HALT} sessions in a row with a realised loss",
                 f"max orders : {MAX_ORDERS_DAY} a day · one stock <= {MAX_SYMBOL_FRAC:.0%} of the book",
                 f"data       : NSE bhavcopy, {HISTORY_DAYS} sessions in {DATA_DIR.name}/"):
        print(line, flush=True)


# ═══════════════════════════════════════════════════════════════════════════
# the running program
# ═══════════════════════════════════════════════════════════════════════════
class App:
    def __init__(self, mode: str):
        self.mode = mode
        self.broker = Broker(mode)
        self.data = DataStore(DATA_DIR)
        self.st: dict = {}
        self.halted = False
        self.ltp: dict[str, float] = {}
        self.ref: dict[str, float] = {}          # last close per symbol (sanity reference)
        self.money: dict | None = None
        self.note = ""
        self.breadth = None
        self.view_sig = ""
        self.lock = threading.Lock()
        self.status_obj: dict | None = None
        self.last_mark = 0.0
        self.last_prepare_try = 0.0
        self.eod_done = False
        self.blocked_msg = ""
        self.final = False
        self.prepared_day = ""

    # -- status heartbeat (a thread, so long downloads never leave the status stale) --
    def refresh_status(self) -> None:
        with self.lock:
            self.status_obj = build_status(self.st, now_ist(), halted=self.halted, ltp=self.ltp, money=self.money,
                                           note=self.data.progress or self.note, signal_view=self.view_sig,
                                           breadth=self.breadth)

    def _heartbeat(self) -> None:
        while True:
            with self.lock:
                if self.final:
                    return
                obj = dict(self.status_obj or {})
                if obj:
                    obj["ts"] = now_ist().isoformat(timespec="seconds")
                    if self.data.progress:
                        obj["note"] = self.data.progress
                    try:
                        write_json_atomic(STATUS_FILE, obj)
                    except OSError:
                        pass
            time.sleep(STATUS_SEC)

    # -- equity -------------------------------------------------------------
    def book_total(self) -> float:
        return sum(book_equity(b) for b in self.st["books"])

    def update_equity(self) -> None:
        st = self.st
        for b in st["books"]:
            for s, h in b["hold"].items():
                if self.ltp.get(s):
                    h["mark"] = self.ltp[s]
        st["equity"] = round(self.book_total(), 2)
        st["peak_equity"] = max(st["peak_equity"], st["equity"])
        if self.mode == "live":
            cash = self.broker.funds()
            if cash is not None:
                hv = sum(h["qty"] * h["mark"] for b in st["books"] for h in b["hold"].values())
                self.money = {"balance": round(cash, 2), "holdings_value": round(hv, 2),
                              "equity": round(cash + hv, 2), "charges_estimated": True, "source": "Angel RMS"}
        else:
            self.money = {"balance": round(sum(b["cash"] for b in st["books"]), 2), "equity": st["equity"],
                          "charges_estimated": True, "source": "paper ledger"}

    # -- start ----------------------------------------------------------------
    def start_state(self) -> None:
        st = load_state()
        if st is None:
            cap = PAPER_START_EQUITY
            if self.mode == "live":
                cash = self.broker.funds()
                if cash is None or cash <= 0:
                    log("Refusing to start: Angel funds could not be read for the first live start")
                    sys.exit(2)
                cap = min(LIVE_CAPITAL_LIMIT, cash)
            st = new_state(cap)
            st["mixed_for"] = now_ist().strftime("%Y-%m")
            log(f"new {self.mode} account: Rs {cap:,.0f} split into {len(TRANCHE_OFFSETS)} tranches of "
                f"{MOM_WEIGHT / len(TRANCHE_OFFSETS):.1%} each, G {GOLD_WEIGHT:.0%}")
        self.st = st
        save_state(st)

    def reconcile(self) -> None:
        """Live, before the open: the ledger may not hold more of a stock than the demat does."""
        st = self.st
        if self.mode != "live" or st.get("reconciled_day") == st["day"]:
            return
        have = self.broker.holdings()
        if have is None:
            log("WARNING: Angel holdings could not be read; ledger not reconciled")
            return
        mine: dict[str, int] = {}
        for b in st["books"]:
            for s, h in b["hold"].items():
                mine[s] = mine.get(s, 0) + h["qty"]
        if mine and all(have.get(s, 0) == 0 for s in mine):
            log("WARNING: Angel shows none of the ledger's holdings; not changing the ledger (check the account)")
            return
        pre_open = hhmm(now_ist()) < MARKET_OPEN
        for s, q in mine.items():
            a = have.get(s, 0)
            if a < q:
                log(f"WARNING: ledger holds {q} {s}, Angel {a}" + ("; ledger reduced" if pre_open else ""))
                if pre_open:
                    short = q - a
                    for b in reversed(st["books"]):
                        h = b["hold"].get(s)
                        if h and short > 0:
                            k = min(short, h["qty"])
                            h["basis"] -= h["basis"] * k / h["qty"]
                            h["qty"] -= k
                            short -= k
                            if h["qty"] <= 0:
                                del b["hold"][s]
            elif a > q and s == LIQUID and pre_open:
                extra = a - q                       # liquid-fund dividend units: belong to the books holding it
                holders = [b for b in st["books"] if s in b["hold"]]
                for i, b in enumerate(holders):
                    k = extra // len(holders) + (1 if i < extra % len(holders) else 0)
                    b["hold"][s]["qty"] += k
                log(f"{s}: {extra} dividend units credited to the books")
        st["reconciled_day"] = st["day"]
        save_state(st)

    # -- morning preparation: data, fills, marks, decisions -----------------
    def prepare(self, now: datetime) -> bool:
        st, today = self.st, now.date()
        if st["last_decided_day"] and st["last_decided_day"] >= self._prev_session_guess(today):
            return True
        complete = self.data.ensure(today, stop=lambda: STOP_REQUESTED)
        missing = self.data.missing_days(today)
        if not complete:
            recent = [d for d in missing if d >= (today - timedelta(days=5)).isoformat()]
            old = [d for d in missing if d not in recent]
            if old or not recent:
                self.note = f"price history incomplete ({len(missing)} days unchecked); retrying"
                self.warn_once(f"WARNING: NSE bhavcopy download incomplete ({len(missing)} days missing, "
                               f"{self.data.last_error or 'no answer'}); retrying every 30 s, no decisions until then")
                return False
            if hhmm(now) < DATA_FALLBACK_AT or self.broker.api is None:
                self.note = f"waiting for NSE bhavcopy {recent[-1]}"
                return False
            if not self.angel_fallback(recent, today):
                return False
        days = self.data.sessions(today)
        if len(days) < MIN_HISTORY:
            self.note = f"only {len(days)} sessions of history (need {MIN_HISTORY})"
            return False
        t_day = days[-1]
        if st["last_decided_day"] == t_day:
            return True
        recent = [d for d in days if d >= (today - timedelta(days=31)).isoformat()]
        if len(recent) < 12:
            log(f"ERROR: only {len(recent)} sessions in the last month in the price history; not deciding")
            self.note = "price history looks incomplete"
            return False
        held = sorted({s for b in st["books"] for s in b["hold"]} | {o["sym"] for o in st["queue"]})
        dates, syms, a = self.data.load(days)
        for old, newsym in self.data.renames.items():
            for b in st["books"]:
                if old in b["hold"] and newsym not in b["hold"]:
                    b["hold"][newsym] = b["hold"].pop(old)
                    log(f"WARNING: {old} now trades as {newsym} (same ISIN); ledger renamed")
            for o in st["queue"]:
                if o["sym"] == old:
                    o["sym"] = newsym
        held = sorted({s for b in st["books"] for s in b["hold"]} | {o["sym"] for o in st["queue"]})
        F = compute_features(dates, syms, a["open"], a["high"], a["low"], a["close"], a["volume"], a["prevclose"],
                             keep_extra=held)
        dstr = [d.date().isoformat() for d in F["dates"]]
        T = len(dstr)
        # corporate actions on held symbols since the last processed day: convert the ledger to current units
        for t, j, f in F["events"]:
            s = F["syms"][j]
            if dstr[t] > (st["last_data_day"] or dstr[-1]):
                for b in st["books"]:
                    h = b["hold"].get(s)
                    if h:
                        newq = int(round(h["qty"] / f))
                        log(f"WARNING: corporate action on {s} ({dstr[t]}, factor {f:.4g}): ledger {h['qty']} -> {newq}")
                        h["qty"], h["avg_px"], h["peak"] = newq, h["avg_px"] * f, h["peak"] * f
        first_new = next((t for t in range(T) if dstr[t] > st["last_data_day"]), T) if st["last_data_day"] else T - 1
        for t in range(first_new, T):
            v = day_view(F, t)
            self.fill_from_bhavcopy(v, dstr[t])
            for b in st["books"]:
                mark_book(b, v, dstr[t])
        v = day_view(F, T - 1)
        self.ref = {s: float(v["close_ff"][j]) for s, j in v["ix"].items() if fin(v["close_ff"][j])}
        self.breadth = round(v["breadth"], 3)
        self.view_sig = "RISK-ON" if v["breadth"] >= BREADTH_ON else "RISK-OFF"
        st["last_data_day"] = t_day
        st["equity"] = round(self.book_total(), 2)
        st["peak_equity"] = max(st["peak_equity"], st["equity"])
        # decisions at t_day's close, for today's open
        last_dec = st["last_decided_day"]
        isreb = {}
        for b in st["books"]:
            if b["kind"] != "mom":
                continue
            isreb[b["name"]] = month_pos(F["dates"], T - 1) == b["off"]
            if last_dec:
                missed = any(month_pos(F["dates"], t) == b["off"] for t in range(T - 1) if dstr[t] > last_dec)
                if missed and not isreb[b["name"]]:
                    b["reb_due"] = True
                    log(f"{b['name']}: missed rebalance carried to today")
        month_end = bool(st["books"]) and st.get("mixed_for") != today.strftime("%Y-%m")
        # unfilled orders from earlier sessions: sells stay queued, buys are dropped unless held back by a guard
        keep = []
        for o in st["queue"]:
            if o.get("status") in ("FILLED", "DROPPED"):
                continue
            if o["side"] == "SELL" or (o.get("held") and o.get("held_days", 0) < QUEUE_DAYS):
                if o["side"] == "BUY":
                    o["status"], o["exec"] = "HELD", today.isoformat()
                keep.append(o)
        pending = {}
        for o in keep:
            if o["side"] == "SELL":
                pending.setdefault(o["book"], set()).add(o["sym"])
        new = decide_all(st["books"], v, isreb, month_end, {k: frozenset(x) for k, x in pending.items()})
        rebal = {k for k, x in isreb.items() if x}
        keep = [o for o in keep if not (o["side"] == "BUY" and o["book"] in rebal)]
        for o in new:
            st["seq"] += 1
            o.update({"id": f"o{st['seq']}", "made": t_day, "exec": today.isoformat(), "status": "QUEUED",
                      "filled": 0, "tries": 0, "broker_id": None})
        st["queue"] = keep + new
        if month_end:
            st["mixed_for"] = today.strftime("%Y-%m")
        st["last_decided_day"] = t_day
        save_state(st)
        tags = [f"{b['name']}{' rebalance' if isreb.get(b['name']) else ''}" for b in st["books"]]
        log(f"decided on {t_day} close: breadth {v['breadth']:.0%} ({self.view_sig}), gold "
            f"{'above' if v['gold_up'] else 'below'} trend, {len(new)} orders for today"
            f"{' (month-end sleeve reset)' if month_end else ''} [{', '.join(tags)}]")
        for o in new:
            log(f"  queued {o['side']} {o['sym']} {'all cash' if o['buy_all'] else 'x' + str(o['qty'])} "
                f"[{o['book']} {o['reason']}]")
        self.note = ""
        return True

    @staticmethod
    def _prev_session_guess(today: date) -> str:
        d = today - timedelta(days=1)
        while d.weekday() >= 5:
            d -= timedelta(days=1)
        return d.isoformat()

    def warn_once(self, msg: str) -> None:
        if msg != getattr(self, "_last_warn", ""):
            self._last_warn = msg
            log(msg)

    def angel_fallback(self, recent: list[str], today: date) -> bool:
        """NSE unreachable for the last session(s): build them from Angel daily candles (most liquid 300 + holdings)."""
        days = self.data.sessions(today)
        if len(days) < MIN_HISTORY:
            return False
        dates, syms, a = self.data.load(days[-80:])
        with np.errstate(invalid="ignore"):
            tv = np.nanmedian(a["close"][-60:] * a["volume"][-60:], axis=0)
        order = [syms[j] for j in np.argsort(-np.nan_to_num(tv, nan=-1))[:300]]
        want = sorted(set(order) | set(SPECIALS) | {s for b in self.st["books"] for s in b["hold"]})
        self.broker.load_tokens(HERE / f"{ALGO_ID}_tokens.json")
        for d in recent:
            if date.fromisoformat(d).weekday() >= 5:
                self.data.closed.add(d)
                continue
            log(f"WARNING: NSE bhavcopy {d} unavailable; using Angel daily candles for {len(want)} symbols")
            df = self.broker.day_candles(want, d)
            if len(df) >= 100:
                self.data.put(d, df, partial=True)
            elif len(df) == 0:
                self.data.closed.add(d)            # nothing traded: a holiday
            else:
                log(f"ERROR: Angel returned only {len(df)} candles for {d}")
                return False
        self.data.save_cal()
        return True

    def fill_from_bhavcopy(self, v: dict, d: str) -> None:
        """Paper orders that found no live quote fill at session d's open from the bhavcopy."""
        st = self.st
        due = [o for o in st["queue"] if o.get("status") == "AWAIT_OPEN" and o["exec"] <= d]   # a holiday: next open
        if not due:
            return
        ix, O = v["ix"], v["open"]
        trades, retry, st["seq"] = paper_execute(st["books"], due, lambda s: float(O[ix[s]]) if s in ix else NAN,
                                                 d, f"{d}T09:15:00", seq0=st["seq"])
        for o in due:
            o["status"] = "QUEUED" if o in retry else "FILLED"
            if o in retry:
                o["exec"] = (date.fromisoformat(d) + timedelta(days=1)).isoformat()
        self.book_trades(trades, datetime.fromisoformat(f"{d}T09:15:00"))
        for o in due:
            if o["side"] == "BUY" and o["status"] == "FILLED":
                b = next(b for b in st["books"] if b["name"] == o["book"])
                h = b["hold"].get(o["sym"])
                if h and h["entry_day"] == d:
                    log(f"ENTER EQ {o['sym']} x{h['qty']} @ {h['avg_px']:.2f} [{o['book']} {o['reason']}, "
                        f"paper fill at the {d} open]")

    def book_trades(self, trades: list, when: datetime) -> None:
        st = self.st
        for rec in trades:
            st["realised_today"] += rec["net"]
            st["realised_week"] += rec["net"]
            day = when.date().isoformat()
            st.setdefault("session_pnl", {})
            st["session_pnl"] = {k: v for k, v in st["session_pnl"].items() if k >= day[:4]}  # this year only
            st["session_pnl"][day] = st["session_pnl"].get(day, 0.0) + rec["net"]
            streak = losing_streak(st["session_pnl"])
            if streak >= CONSEC_LOSS_HALT and streak != st["consec_losses"]:
                st["sit_out_next"] = True                 # applied to the next session the program runs
                log(f"WARNING: {streak} sessions in a row with a realised loss; no new buys next session")
            st["consec_losses"] = streak
            st["equity"] = round(self.book_total(), 2)
            append_trade(self.mode, trade_row(rec, when, st["equity"]))
            log(f"EXIT {rec['reason']} EQ {rec['sym']} @ {rec['exit_px']:.2f} net {rec['net']:+,.2f} "
                f"[{rec['book']}, {rec['qty']} shares]")
        save_state(st)

    # -- execution ------------------------------------------------------------
    def due_orders(self, today: str) -> list:
        return [o for o in self.st["queue"] if o.get("status") in ("QUEUED", "PLACED", "HELD") and o["exec"] <= today]

    def execute_due(self, now: datetime) -> None:
        st, today = self.st, now.date().isoformat()
        due = self.due_orders(today)
        if not due or not (ENTRY_START <= hhmm(now) < "15:28"):
            return
        sells = [o for o in due if o["side"] == "SELL"]
        buys = [o for o in due if o["side"] == "BUY"]
        if sells:
            self.run_orders(sells, now)
            if any(o.get("status") == "PLACED" for o in sells):
                return                                   # buys wait until the sells are confirmed
        if buys and hhmm(now) < ENTRY_CUTOFF:
            why = entry_blocked(st, self.halted, now)
            if why:
                if why != self.blocked_msg:
                    log(f"{why}: {len(buys)} buys held back")
                    self.blocked_msg = why
                for o in buys:
                    if not o.get("held"):
                        o["held"], o["held_days"] = True, 0
                    o["status"] = "HELD"
                    o["held_days"] = o.get("held_days", 0) + (1 if o.get("held_on") != today else 0)
                    o["held_on"] = today
                save_state(st)
                return
            self.run_orders(buys, now)
        save_state(st)

    def run_orders(self, orders: list, now: datetime) -> None:
        """Send one side's orders: paper fills at the quoted open (or waits for the bhavcopy), live sends market
        orders and books the fills Angel confirms."""
        st = self.st
        by = {b["name"]: b for b in st["books"]}
        q = self.broker.quotes(sorted({o["sym"] for o in orders}))
        today = now.date().isoformat()
        ts = now.isoformat(timespec="seconds")
        for o in orders:
            if o.get("status") == "PLACED":
                continue
            b = by[o["book"]]
            quote = q.get(o["sym"])
            if self.mode != "live":
                if not quote or quote["volume"] <= 0:
                    if self.broker.api is None:
                        o["status"], o["exec"] = "AWAIT_OPEN", today       # filled from the bhavcopy tomorrow
                        continue
                    log(f"WARNING: no quote for {o['sym']} today; order kept for tomorrow")
                    o["exec"] = (now.date() + timedelta(days=1)).isoformat()
                    continue
            if o["side"] == "SELL":
                h = b["hold"].get(o["sym"])
                if not h:
                    o["status"] = "DROPPED"
                    continue
                o["qty"] = min(o["qty"], h["qty"])
            px = (quote or {}).get("ltp") or NAN
            if self.mode != "live" and hhmm(now) < "09:30" and (quote or {}).get("open"):
                px = quote["open"]                       # paper: the open, as the backtest
            ref = self.ref.get(o["sym"], NAN)
            if self.mode == "live" and not fin(px):
                px = ref
            if not price_sane(px, ref):
                log(f"WARNING: {o['sym']} quote {px} vs last close {ref}: order skipped today (split or bad data?)")
                if o["side"] == "SELL":
                    o["exec"] = (now.date() + timedelta(days=1)).isoformat()
                else:
                    o["status"] = "DROPPED"
                continue
            if st["orders_today"] >= MAX_ORDERS_DAY:
                log("WARNING: max orders for the day reached; remaining orders wait for tomorrow")
                return
            if o["side"] == "BUY":
                fpx = px * (1 + SLIPPAGE)
                n = min(buy_qty(o, b["cash"], fpx), symbol_cap_qty(st["books"], o["sym"], fpx))
                if self.mode == "live":
                    cash = self.broker.funds()
                    if cash is not None:
                        n = min(n, int(max(cash - 50, 0) // (fpx * 1.0012)))
                if n < 1:
                    o["status"] = "DROPPED"
                    continue
                o["qty"] = n
            if self.mode != "live":
                fpx = px * (1 - SLIPPAGE) if o["side"] == "SELL" else px * (1 + SLIPPAGE)
                self.book_fill(o, o["qty"], fpx, today, ts)
                o["status"] = "FILLED"
                st["orders_today"] += 1
                continue
            if o["side"] == "SELL":
                have = self.broker.holdings()
                if have is not None and have.get(o["sym"], 0) < o["qty"]:
                    log(f"WARNING: Angel holds {have.get(o['sym'], 0)} {o['sym']}, selling that instead of {o['qty']}")
                    o["qty"] = have.get(o["sym"], 0)
                    if o["qty"] < 1:
                        o["tries"] = o.get("tries", 0) + 1
                        o["exec"] = (now.date() + timedelta(days=1)).isoformat()
                        if o["tries"] >= SELL_RETRY_DAYS:
                            o["status"] = "DROPPED"
                        continue
            o["ref_open"] = (quote or {}).get("open") or None   # the official open, once the auction has printed
            o["ref_px"] = px
            oid = self.broker.place(o["sym"], o["side"], o["qty"])
            st["orders_today"] += 1
            if not oid:
                o["tries"] = o.get("tries", 0) + 1
                if o["side"] == "BUY" or o["tries"] >= SELL_RETRY_DAYS:
                    o["status"] = "DROPPED"
                else:
                    o["exec"] = (now.date() + timedelta(days=1)).isoformat()
                continue
            o["broker_id"], o["status"] = oid, "PLACED"
            save_state(st)
        if self.mode == "live":
            self.confirm(orders, now)
        save_state(st)

    def confirm(self, orders: list, now: datetime) -> None:
        """Live: wait (up to FILL_WAIT_SEC) for Angel to report each placed order, then book the fill."""
        st = self.st
        t0 = time.time()
        while not STOP_REQUESTED:
            placed = [o for o in orders if o.get("status") == "PLACED"]
            if not placed:
                return
            book = self.broker.order_states()
            for o in placed:
                s = book.get(o["broker_id"])
                if not s:
                    continue
                status, filled, avg, text = s
                if status == "complete" or (status in ("cancelled", "rejected") and filled > 0):
                    ref = o.get("ref_open") or o.get("ref_px") or NAN
                    bps = slip_bps(o["side"], avg, ref)
                    if fin(bps):
                        sl = st.setdefault("slip", {"n": 0, "sum": 0.0})
                        sl["n"] += 1
                        sl["sum"] += bps
                        log(f"{o['sym']} FILLED {filled} @ {avg:.2f} ({bps:+.0f} bps vs "
                            f"{'the open' if o.get('ref_open') else 'the quote'} {ref:.2f}; "
                            f"average {sl['sum'] / sl['n']:+.0f} bps over {sl['n']} fills, backtest assumes "
                            f"{SLIPPAGE * 1e4:.0f})")
                    else:
                        log(f"{o['sym']} FILLED {filled} @ {avg:.2f}")
                    self.book_fill(o, filled, avg, now.date().isoformat(), now_ist().isoformat(timespec="seconds"))
                    o["status"], o["filled"] = "FILLED", filled
                    if filled < o["qty"] and o["side"] == "SELL":
                        st["queue"].append({**o, "id": o["id"] + "r", "qty": o["qty"] - filled, "status": "QUEUED",
                                            "broker_id": None,
                                            "exec": (now.date() + timedelta(days=1)).isoformat()})
                elif status == "rejected":
                    log(f"{o['sym']} REJECTED by Angel: {text}")
                    if o["side"] == "SELL":
                        log("WARNING: a sell of a delivery holding was refused. If DDPI/POA is not active on the "
                            "Angel account, authorise the holding (eDIS) in the Angel app before the next open")
                    o["tries"] = o.get("tries", 0) + 1
                    if o["side"] == "SELL" and o["tries"] < SELL_RETRY_DAYS:
                        o["status"], o["broker_id"] = "QUEUED", None
                        o["exec"] = (now.date() + timedelta(days=1)).isoformat()
                    else:
                        o["status"] = "DROPPED"
                elif status == "cancelled":
                    o["status"] = "DROPPED" if o["side"] == "BUY" else "QUEUED"
                    o["broker_id"] = None
                    o["exec"] = (now.date() + timedelta(days=1)).isoformat()
            save_state(st)
            if time.time() - t0 > FILL_WAIT_SEC:
                left = [o["sym"] for o in orders if o.get("status") == "PLACED"]
                if left:
                    log(f"WARNING: still waiting for Angel to confirm {', '.join(left)}; will check again")
                return
            time.sleep(2.0)

    def book_fill(self, o: dict, qty: int, fpx: float, day: str, ts: str) -> None:
        st = self.st
        b = next(b for b in st["books"] if b["name"] == o["book"])
        turn = qty * fpx
        if o["side"] == "SELL":
            if o["sym"] not in b["hold"]:
                return
            rec = apply_sell(b, o["sym"], qty, fpx, charges(turn, True, brokerage(turn)))
            rec["reason"] = o["reason"]
            st["fills_today"] += 1
            self.book_trades([rec], datetime.fromisoformat(ts))
        else:
            st["seq"] += 1
            apply_buy(b, o["sym"], qty, fpx, charges(turn, False, brokerage(turn)), day, ts, o["reason"], st["seq"])
            st["fills_today"] += 1
            log(f"ENTER EQ {o['sym']} x{qty} @ {fpx:.2f} [{o['book']} {o['reason']}]")
        st["equity"] = round(self.book_total(), 2)
        save_state(st)

    # -- intraday -------------------------------------------------------------
    def mark_intraday(self, now: datetime) -> None:
        st = self.st
        held = sorted({s for b in st["books"] for s in b["hold"]})
        if held and self.broker.api is not None:
            q = self.broker.quotes(held)
            self.ltp.update({s: x["ltp"] for s, x in q.items() if x["ltp"] > 0 and x["volume"] > 0})
        self.update_equity()
        if not ("09:15" <= hhmm(now) < "15:28"):
            return
        queued = {(o["book"], o["sym"]) for o in st["queue"] if o["side"] == "SELL" and
                  o.get("status") in ("QUEUED", "PLACED", "AWAIT_OPEN")}
        stops = []
        for b in st["books"]:
            for s, h in b["hold"].items():
                if s not in SAFE_SET and (b["name"], s) not in queued and hard_stop_hit(h, self.ltp.get(s, NAN)):
                    stops.append((b, s, h))
        for b, s, h in stops:
            log(f"WARNING: {s} at {self.ltp[s]:.2f} is {HARD_STOP_FRAC:.0%} below its highest close {h['peak']:.2f}")
            st["seq"] += 1
            o = {**_order(b, s, "SELL", h["qty"], "HARDSTOP"), "id": f"o{st['seq']}", "made": st["day"],
                 "exec": st["day"], "status": "QUEUED", "filled": 0, "tries": 0, "broker_id": None}
            st["queue"].append(o)
            if s not in b["blocked"]:
                b["blocked"].append(s)
        if stops:
            save_state(st)

    def exit_all(self, ctl_id: str, now: datetime) -> None:
        st = self.st
        st["handled_exit_ids"] = (st["handled_exit_ids"] + [ctl_id])[-20:]
        n = 0
        for b in st["books"]:
            for s, h in b["hold"].items():
                st["seq"] += 1
                st["queue"].append({**_order(b, s, "SELL", h["qty"], "MANUAL"), "id": f"o{st['seq']}",
                                    "made": st["day"], "exec": st["day"], "status": "QUEUED", "filled": 0,
                                    "tries": 0, "broker_id": None})
                n += 1
        st["queue"] = [o for o in st["queue"] if not (o["side"] == "BUY" and o.get("status") in ("QUEUED", "HELD"))]
        log(f"desk: sell now: {n} holdings queued for sale (MANUAL); later rebalances may buy again unless "
            f"entries are halted")
        save_state(st)

    def shutdown(self, reason: str) -> None:
        st = self.st
        if st:
            for o in st["queue"]:
                if o.get("status") == "PLACED" and o.get("broker_id"):
                    self.broker.cancel(o["broker_id"])
                    o["status"] = "QUEUED" if o["side"] == "SELL" else "DROPPED"
                    log(f"cancelled unfilled order {o['broker_id']} ({o['side']} {o['sym']})")
            self.end_of_day()
            save_state(st)
        with self.lock:
            self.final = True
            write_json_atomic(STATUS_FILE, build_status(st or new_state(0), now_ist(), state="STOPPED", reason=reason))
        n = sum(len(b["hold"]) for b in st["books"]) if st else 0
        log(f"stopped ({reason}): {n} holdings kept overnight by design")

    def end_of_day(self) -> None:
        if self.eod_done or not self.st:
            return
        st = self.st
        self.eod_done = True
        n = sum(len(b["hold"]) for b in st["books"])
        log(f"END OF DAY book equity Rs {st['equity']:,.2f}, day {st['equity'] - st['day_start_equity']:+,.2f}, "
            f"realised {st['realised_today']:+,.2f}, {n} holdings, {st['fills_today']} fills")

    # -- main loop --------------------------------------------------------------
    def run(self) -> int:
        global STATE_FILE
        STATE_FILE = HERE / f"{ALGO_ID}_state_{self.mode}.json"
        signal.signal(signal.SIGINT, _on_sigint)
        prior = load_state()
        startup_block(self.mode, prior["capital"] if prior else
                      (PAPER_START_EQUITY if self.mode == "paper" else LIVE_CAPITAL_LIMIT))
        self.broker.login()
        self.start_state()
        if self.broker.api is not None:
            self.broker.load_tokens(HERE / f"{ALGO_ID}_tokens.json")
        new_day(self.st, now_ist())
        self.refresh_status()
        threading.Thread(target=self._heartbeat, daemon=True).start()
        self.reconcile()
        while True:
            now = now_ist()
            if STOP_REQUESTED:
                self.shutdown("SIGINT")
                return 0
            new_day(self.st, now)
            ctl = control_state(self.st["handled_exit_ids"])
            if ctl["halt"] != self.halted:
                log("desk: new buys halted" if ctl["halt"] else "desk: new buys allowed")
            self.halted = ctl["halt"]
            if ctl["exit_now_id"]:
                self.exit_all(ctl["exit_now_id"], now)
            if self.prepared_day != self.st["day"] and time.time() - self.last_prepare_try > 30:
                self.last_prepare_try = time.time()
                try:
                    if self.prepare(now):
                        self.prepared_day = self.st["day"]
                except Exception as e:  # noqa: BLE001  (keep running: holdings need the status and the stops)
                    log(f"ERROR: preparation failed: {_short(e)}")
            if now.weekday() < 5 and "09:15" <= hhmm(now) < "15:30":
                self.execute_due(now)
                if time.time() - self.last_mark > MARK_SEC:
                    self.last_mark = time.time()
                    self.mark_intraday(now)
            elif time.time() - self.last_mark > MARK_SEC * 4:
                self.last_mark = time.time()
                self.update_equity()
            if hhmm(now) >= END_OF_DAY:
                self.end_of_day()
            self.refresh_status()
            time.sleep(LOOP_SEC)


def fetch_only() -> int:
    ds = DataStore(DATA_DIR)
    ok = ds.ensure(now_ist().date(), max_new=1000)
    n = len(ds.sessions(now_ist().date()))
    print(f"history: {n} sessions in {DATA_DIR}{'' if ok else ' (incomplete: run again)'}")
    return 0 if ok and n >= MIN_HISTORY else 1


# ═══════════════════════════════════════════════════════════════════════════
# self-test: offline, no network, no credentials
# ═══════════════════════════════════════════════════════════════════════════
def selftest() -> int:
    import tempfile

    passed = failed = 0

    def ck(name: str, cond) -> None:
        nonlocal passed, failed
        if cond:
            passed += 1
        else:
            failed += 1
            print(f"FAIL  {name}")

    # costs
    ck("buy charges", abs(charges(10_000, False, 0.0) - (10_000 * (0.0000297 + 1e-6 + 0.001 + 0.00015)
                                                         + 0.18 * 10_000 * (0.0000297 + 1e-6))) < 1e-9)
    ck("sell charges include DP", abs(charges(10_000, True, 0.0) - charges(10_000, False, 0.0) - (DP_CHARGE - 1.5)) < 1e-9)
    ck("brokerage capped", brokerage(100_000) == BROKERAGE_RS and abs(brokerage(5_000) - 5.0) < 1e-9)
    ck("slippage sign: dearer buy and cheaper sell are both positive",
       abs(slip_bps("BUY", 100.2, 100.0) - 20) < 1e-6 and abs(slip_bps("SELL", 99.8, 100.0) - 20) < 1e-6)
    ck("slippage summary", slippage_summary({"slip": {"n": 4, "sum": 60.0}})["avg_bps"] == 15.0
       and slippage_summary({}) is None and not fin(slip_bps("BUY", 100.0, NAN)))

    # split adjustment: a real 1:2 split is adjusted, a crash-day gap down that recovers is not
    C = np.array([[100.0, 100], [102, 101], [51.5, 70], [52, 99]])
    O = np.array([[100.0, 100], [101, 100], [51, 50], [51.5, 98]])
    O2, H2, L2, C2, ev = adjust_splits(O, O, O, C)
    ck("split adjusted", abs(C2[1, 0] - 51.0) < 1e-9 and C2[3, 0] == 52)
    ck("gap-down open not a split", C2[1, 1] == 101 and len(ev) == 1)
    PC = np.full_like(C, np.nan)
    PC[2, 1] = 101 / 3
    _, _, _, C3, ev3 = adjust_splits(O, O, O, C, PC)
    ck("NSE previous close drives the factor", abs(C3[1, 1] - 101 / 3) < 1e-9 and len(ev3) == 2)
    ck("deep factor (1:100) adjusted", abs(adjust_splits(np.array([[5000.0], [50.5]]), np.array([[5000.0], [50.5]]),
                                                         np.array([[5000.0], [50.5]]),
                                                         np.array([[5000.0], [50.2]]))[3][0, 0] - 50.0) < 1e-9)

    # features on a synthetic panel: score, averages, breadth, gold trend
    T, rng = 330, np.random.default_rng(7)
    syms = [f"S{i:02d}" for i in range(12)] + ["GOLDBEES", "LIQUIDBEES", "NIFTYBEES"]
    K = len(syms)
    drift = np.r_[np.linspace(-0.001, 0.002, 12), 0.001, 0.0, 0.0005]
    noise = rng.normal(0, 0.01, (T, K))
    noise[:, 13] = 0.0
    C = 100 * np.exp(np.cumsum(drift + noise, axis=0))
    V = np.full((T, K), 1e5)
    V[:, :12] *= np.arange(12, 0, -1)
    dates = list(pd.bdate_range("2025-01-01", periods=T))
    F = compute_features(dates, syms, C, C, C, C, V)
    t = T - 1
    ck("score = 12-1 month return / vol", abs(F["score"][t, 5] - (C[t - 21, 5] / C[t - 252, 5] - 1) / F["vol63"][t, 5]) < 1e-9)
    ck("100-day average", abs(F["sma100"][t, 3] - np.mean(C[-100:, 3])) < 1e-9)
    ck("liquid fund flagged as ETF", F["etf"][F["ix"]["LIQUIDBEES"]] and not F["etf"][F["ix"]["S05"]])
    ck("ETFs never eligible", not F["elig"][:, [F["ix"][s] for s in ("GOLDBEES", "NIFTYBEES", "LIQUIDBEES")]].any())
    ck("breadth in [0, 1]", 0 <= F["breadth"][t] <= 1)
    ck("gold trend up on a rising gold", bool(F["gold_up"][t]))
    ck("month position", month_pos([pd.Timestamp(x) for x in ("2026-01-30", "2026-02-02", "2026-02-03")], 2) == 1)

    # tranche decisions on hand-made sessions
    def view(close, breadth=0.7, sma=None, vol=None, score=None, elig=None, gold_ok=True, gold_up=True):
        ss = list(close)
        n = len(ss)
        return {"syms": ss, "ix": {s: j for j, s in enumerate(ss)}, "close": np.array([close[s] for s in ss], float),
                "close_ff": np.array([close[s] for s in ss], float), "open": np.array([close[s] for s in ss], float),
                "sma100": np.array([(sma or {}).get(s, 0.0) for s in ss], float),
                "vol63": np.array([(vol or {}).get(s, 0.3) for s in ss], float),
                "score": np.array([(score or {}).get(s, np.nan) for s in ss], float),
                "elig": np.array([(elig or {}).get(s, False) for s in ss], bool),
                "breadth": breadth, "gold_safe_ok": gold_ok, "gold_up": gold_up, "date": "2026-12-17", "n": n}

    def held(book, sym, qty, px, peak):
        book["hold"][sym] = {"qty": qty, "basis": qty * px, "avg_px": px, "entry_day": "2026-11-01",
                             "entry_ts": "2026-11-01T09:15:00", "peak": peak, "mark": px, "seq": 1, "why": "NEW"}

    b = new_book("T1", "mom", 0.0)
    held(b, "AAA", 10, 100, 200)
    o = tranche_decide(b, view({"AAA": 149.0, "GOLDBEES": 50, "LIQUIDBEES": 1000}), False)
    ck("trailing stop: close below 75% of the highest close", o and o[0]["reason"] == "STOP" and "AAA" in b["blocked"])
    b = new_book("T1", "mom", 0.0)
    held(b, "AAA", 10, 100, 160)
    ck("holds above the stop", tranche_decide(b, view({"AAA": 150.0, "GOLDBEES": 50, "LIQUIDBEES": 1000},
                                                      sma={"AAA": 140}), False) == [])
    ck("SMA exit", tranche_decide(b, view({"AAA": 130.0, "GOLDBEES": 50, "LIQUIDBEES": 1000},
                                          sma={"AAA": 140}), False)[0]["reason"] == "SMA")
    b = new_book("T1", "mom", 0.0)
    held(b, "AAA", 10, 100, 120)
    o = tranche_decide(b, view({"AAA": 115.0, "GOLDBEES": 50, "LIQUIDBEES": 1000}, breadth=0.4), False)
    if REGIME_DAILY:
        ck("regime exit, not blocked", o[0]["reason"] == "REGIME" and "AAA" not in b["blocked"])
    else:
        ck("no regime exit between rebalances", o == [])
    # rebalance: 3 targets by score, inverse-vol weights, cap 2/k
    b = new_book("T1", "mom", 30_000.0)
    cl = {"A": 100.0, "B": 100.0, "C": 100.0, "D": 100.0, "GOLDBEES": 50.0, "LIQUIDBEES": 1000.0}
    sc = {"A": 3.0, "B": 2.0, "C": 1.0, "D": 0.5}
    el = {s: True for s in "ABCD"}
    o = tranche_decide(b, view(cl, score=sc, elig=el, vol={"A": 0.2, "B": 0.4, "C": 0.4}), True)
    ck("rebalance buys the top 3", [x["sym"] for x in o] == ["A", "B", "C"] and all(x["side"] == "BUY" for x in o))
    ck("inverse-vol sizing", o[0]["qty"] == int(30_000 * 0.5 // (100 * 1.001)) and o[1]["qty"] == int(30_000 * 0.25 // 100.1))
    b = new_book("T1", "mom", 0.0)
    held(b, "D", 300, 100, 100)
    o = tranche_decide(b, view(cl, score=sc, elig=el), True)
    why = {x["sym"]: x["reason"] for x in o}
    ck("buffer keeps a holding ranked 4th of 9 (trimmed to its weight, not sold)",
       why.get("D") == "TRIM" and set(why) == {"A", "B", "D"})
    b = new_book("T1", "mom", 0.0)
    held(b, "D", 300, 100, 100)
    o = tranche_decide(b, view(cl, score=sc, elig={"A": True, "B": True, "C": True}, breadth=0.4, gold_ok=True), True)
    ck("risk-off at rebalance: stocks out, 98% to gold",
       [(x["sym"], x["side"]) for x in o] == [("D", "SELL"), ("GOLDBEES", "BUY")]
       and o[1]["qty"] == int(30_000 * 0.98 // (50 * 1.001)))
    b = new_book("T1", "mom", 30_000.0)
    o = tranche_decide(b, view(cl, breadth=0.4, gold_ok=False), True)
    ck("risk-off with gold below trend: LIQUIDBEES", o and o[0]["sym"] == "LIQUIDBEES")
    b = new_book("T1", "mom", 0.0)
    held(b, "A", 200, 100, 100)
    held(b, "B", 50, 100, 100)
    o = tranche_decide(b, view(cl, score=sc, elig=el, vol={"A": 0.3, "B": 0.3, "C": 0.3}), True)
    kinds = {x["sym"]: x["reason"] for x in o}
    ck("bands: trim above 1.3x, top up below 0.7x", kinds.get("A") == "TRIM" and kinds.get("B") == "TOPUP")
    # gold sleeve and the month-end mix
    g = new_book("G", "gold", 10_000.0)
    o = gold_decide(g, view(cl, gold_up=True))
    ck("gold on: buy GOLDBEES with all cash", o[-1]["sym"] == GOLD and o[-1]["buy_all"])
    held(g, GOLD, 100, 50, 50)
    o = gold_decide(g, view(cl, gold_up=False))
    ck("gold off: sell, park in LIQUIDBEES", [x["sym"] for x in o] == [GOLD, LIQUID])
    books = [new_book("T1", "mom", 10_000.0), new_book("G", "gold", 0.0)]
    held(books[0], "A", 200, 100, 100)
    held(books[1], GOLD, 200, 50, 50)
    import copy
    books2 = copy.deepcopy(books)
    ks = mix_transfer(books, view(cl), mode="rescale")
    ck("mix: gold sleeve back to 35% of the total", abs(book_equity(books[1]) - 14_000) < 1e-6
       and abs(ks["G"] - 1.4) < 1e-9 and abs(ks["T1"] - 26_000 / 30_000) < 1e-9)
    mo = mix_orders(books[0], view(cl), ks["T1"]) + mix_orders(books[1], view(cl), ks["G"])
    ck("mix rescale: holdings scaled", [(x["sym"], x["side"], x["qty"]) for x in mo] == [("A", "SELL", 27), (GOLD, "BUY", 80)])
    ks = mix_transfer(books2, view(cl), mode="cash")
    ck("mix cash: tranche settles later, gold book trades", ks["T1"] == 1.0 and abs(ks["G"] - 1.4) < 1e-9
       and abs(books2[0]["cash"] - 6_000) < 1e-6)
    # fills: sells first, buys within cash, symbol cap
    b = new_book("T1", "mom", 1_000.0)
    held(b, "A", 10, 100, 100)
    tr, rt, _ = paper_execute([b], [_order(b, "B", "BUY", 15, "NEW"), _order(b, "A", "SELL", 10, "RANK")],
                              lambda s: 100.0, "2026-12-18", "2026-12-18T09:15:00", brk_fn=lambda x: 0.0,
                              use_cap=False)
    ck("sells fill first and fund the buy (cash alone buys 9)", tr and tr[0]["sym"] == "A" and b["hold"]["B"]["qty"] == 15)
    ck("cash never negative after fills", b["cash"] >= 0)
    ck("net = gross - charges", abs(tr[0]["gross"] - tr[0]["charges"] - tr[0]["net"]) < 1e-9)
    b = new_book("T1", "mom", 100_000.0)
    ck("symbol cap 45%", symbol_cap_qty([b], "A", 100.0) == 450 and symbol_cap_qty([b], GOLD, 100.0) > 10 ** 6)
    b = new_book("T1", "mom", 1_000.0)
    held(b, "A", 10, 100, 100)
    _, rt, _ = paper_execute([b], [_order(b, "A", "SELL", 10, "RANK")], lambda s: NAN, "d", "2026-12-18T09:15:00")
    ck("suspended sell retried", rt and "A" in b["hold"])
    # intraday safety nets
    ck("losing streak counts sessions", losing_streak({"2026-12-01": -5, "2026-12-02": 3, "2026-12-03": -1,
                                                       "2026-12-04": -2}) == 2)
    ck("hard stop", hard_stop_hit({"peak": 100.0}, 64.9) and not hard_stop_hit({"peak": 100.0}, 66.0))
    ck("price sanity", price_sane(105, 100) and not price_sane(50, 100))
    # guards
    nt = datetime(2026, 12, 18, 9, 20)
    st = new_state(50_000)
    st["day"] = "2026-12-18"
    ck("buys allowed in window", entry_blocked(st, False, nt) == "")
    ck("desk halt blocks", entry_blocked(st, True, nt) != "")
    ck("outside window blocks", entry_blocked(st, False, nt.replace(hour=15, minute=10)) != "")
    st["equity"] = 50_000 * (1 - DAILY_LOSS_LIMIT_PCT) - 1
    ck("daily kill blocks", "DAILY KILL" in entry_blocked(st, False, nt))
    st["equity"], st["day_start_equity"] = 44_000, 44_000
    ck("weekly kill blocks", "WEEKLY KILL" in entry_blocked(st, False, nt))
    st["equity"] = st["day_start_equity"] = st["week_start_equity"] = 34_000
    ck("drawdown halt blocks", "DRAWDOWN" in entry_blocked(st, False, nt))
    st["equity"], st["sit_out_day"] = 50_000, "2026-12-18"
    st["peak_equity"] = 50_000
    ck("losing streak pauses", "losing" in entry_blocked(st, False, nt))
    st["sit_out_day"], st["orders_today"] = "", MAX_ORDERS_DAY
    ck("max orders blocks", "max orders" in entry_blocked(st, False, nt))
    ck("new state splits 65/35", abs(sum(book_equity(x) for x in new_state(50_000)["books"] if x["kind"] == "mom")
                                     - 32_500) < 1e-6)
    # bhavcopy parsing (new NSE format, synthetic rows)
    hdr = "TradDt,BizDt,Sgmt,Src,FinInstrmTp,FinInstrmId,ISIN,TckrSymb,SctySrs,OpnPric,HghPric,LwPric,ClsPric,PrvsClsgPric,TtlTradgVol\n"
    raw = (hdr + "2026-12-17,2026-12-17,CM,NSE,STK,1,X,AAA,EQ,10,11,9,10.5,10,1000\n"
           "2026-12-17,2026-12-17,CM,NSE,STK,2,Y,BBB,BE,5,5,5,5,5,10\n").encode()
    bz = io.BytesIO()
    with zipfile.ZipFile(bz, "w") as z:
        z.writestr("x.csv", raw)
    df = parse_bhavcopy(bz.getvalue())
    ck("bhavcopy: EQ rows only", list(df.sym) == ["AAA"] and df.close.iloc[0] == 10.5 and df.prevclose.iloc[0] == 10)
    with tempfile.TemporaryDirectory() as d:
        ds = DataStore(Path(d))
        ds.put("2026-12-16", pd.DataFrame({"sym": ["OLDNAME", "KEEP"], "isin": ["INE1", "INE2"], "open": [10, 5],
                                           "high": [10, 5], "low": [10, 5], "close": [10, 5], "prevclose": [10, 5],
                                           "volume": [1, 1]}))
        ds.put("2026-12-17", pd.DataFrame({"sym": ["NEWNAME", "KEEP"], "isin": ["INE1", "INE2"], "open": [11, 5],
                                           "high": [11, 5], "low": [11, 5], "close": [11, 5], "prevclose": [10, 5],
                                           "volume": [1, 1]}))
        _, sy, ar = ds.load(["2026-12-16", "2026-12-17"])
        ck("renamed stock keeps its history (by ISIN)", sy == ["KEEP", "NEWNAME"] and ar["close"][0, 1] == 10
           and ds.renames == {"OLDNAME": "NEWNAME"})
    # files and control
    global STATUS_FILE, CONTROL_FILE, HERE, STATE_FILE
    old = (STATUS_FILE, CONTROL_FILE, HERE, STATE_FILE)
    with tempfile.TemporaryDirectory() as d:
        HERE, STATUS_FILE = Path(d), Path(d) / "x_status.json"
        CONTROL_FILE, STATE_FILE = Path(d) / "gk50k_control.json", Path(d) / "x_state.json"
        s0 = new_state(50_000)
        held(s0["books"][0], "AAA", 10, 100, 110)
        write_json_atomic(STATUS_FILE, build_status(s0, now_ist()))
        sj = json.loads(STATUS_FILE.read_text())
        ck("status has ts, pid, equity", {"ts", "pid", "equity"} <= set(sj) and sj["pid"] == os.getpid())
        ck("status position lists holdings", sj["position"]["holdings"][0]["tsym"] == "AAA")
        ck("status position null when flat",
           json.loads(json.dumps(build_status(new_state(1000), now_ist())))["position"] is None)
        stp = build_status(s0, now_ist(), state="STOPPED", reason="SIGINT")
        ck("stopped status", stp["state"] == "STOPPED" and "equity" not in stp)
        save_state(s0)
        ck("state round trip", load_state()["books"][0]["hold"]["AAA"]["qty"] == 10)
        ck("no control file = allow", control_state([]) == {"halt": False, "exit_now_id": None})
        CONTROL_FILE.write_text(json.dumps({"entries": "halt", "exit_now": {"id": "a1", "ts": time.time()}}))
        c = control_state([])
        ck("control halt + exit", c["halt"] and c["exit_now_id"] == "a1")
        ck("exit id honoured once", control_state(["a1"])["exit_now_id"] is None)
        CONTROL_FILE.write_text(json.dumps({"exit_now": {"id": "b2", "ts": time.time() - 500}}))
        ck("stale exit ignored", control_state([])["exit_now_id"] is None)
        CONTROL_FILE.write_text("not json")
        ck("bad control file = allow", control_state([])["halt"] is False)
        rec = {"sym": "AAA", "book": "T1", "qty": 10, "entry_px": 100.0, "exit_px": 110.0, "gross": 100.0,
               "charges": 20.0, "net": 80.0, "entry_ts": "2026-11-01T09:15:00", "peak_pct": 12.0, "seq": 7,
               "reason": "STOP", "part": 0}
        append_trade("paper", trade_row(rec, datetime(2026, 12, 18, 9, 16), 50_080))
        append_trade("paper", trade_row({**rec, "seq": 8}, datetime(2026, 12, 18, 9, 16), 50_160))
        rows = list(csv.DictReader((Path(d) / f"{ALGO_ID}_trades_paper.csv").open()))
        ck("paper trades csv", len(rows) == 2 and rows[0]["entry_ts"] == "2026-11-01 09:15:00" and rows[0]["net"] == "80.0")
        ck("dedupe keys unique", len({(r["entry_ts"], r["right"], r["strike"]) for r in rows}) == 2)
        ck("live and paper files differ", trades_file("live") != trades_file("paper") and "paper" in trades_file("paper").name)
    STATUS_FILE, CONTROL_FILE, HERE, STATE_FILE = old
    print(f"SELFTEST: {passed} passed, {failed} failed")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=NAME)
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--paper", action="store_true", help="real market data, simulated fills")
    g.add_argument("--live", action="store_true", help="REAL MONEY")
    g.add_argument("--selftest", action="store_true")
    g.add_argument("--fetch", action="store_true", help="download the price history, then exit")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(selftest())
    if a.fetch:
        sys.exit(fetch_only())
    env_mode = os.environ.get("MERIDIAN_TRADING_MODE", "paper")
    mode = "live" if a.live else "paper" if a.paper else ("live" if env_mode == "live" else "paper")
    sys.exit(App(mode).run())
