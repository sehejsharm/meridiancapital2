"""Multi-day trades on monthly options, priced from the NSE bhavcopy.

* Decide at 15:00 from the index (one-minute data; nothing later is used).
* Fill at that session's official option close, which NSE computes from the
  last half hour (15:00-15:30): the execution window starts after the decision.
* Later sessions: a premium stop is hit if the day's low reaches it; the fill
  is the stop, or the open if the option opened through it. Exit rules are
  read at 15:00 and filled at the close. The position is closed at the close
  of the last session allowed before expiry.
* Only traded rows (volume > 0) are used. Slippage on every fill.
"""
from __future__ import annotations
import math
from datetime import date
from research import bhav, data as D
from research.positional import daily, pick_expiry, sessions_left
from research.sim import Costs, Trade

SIG = D.hm2m(15, 0)


def run(sym: str, signal, exit_rule, p: dict, start: date | None = None, end: date | None = None,
        lot: int | None = None) -> list[Trade]:
    from research.runner import LOT
    lot = lot or LOT[sym]
    costs = Costs(exchange="NSE", slip_pct=p.get("slip_pct", 0.005), slip_min=p.get("slip_min", 0.5))
    dl = daily(sym, SIG)
    days = dl.days
    tab = bhav.table(sym)
    exps = bhav.monthly_expiries(bhav.load(sym)) if p.get("monthly", True) else sorted(bhav.load(sym).e.unique())
    step = D.STRIKE_STEP[sym]
    trades = []
    i = 60
    while i < len(days):
        d = days[i]
        if end and d > end:
            break
        if (start and d < start) or not (side := signal(dl, i, p)):
            i += 1
            continue
        got = pick_expiry(exps, days, i, p.get("min_dte", 10))
        if got is None:
            i += 1
            continue
        exp, left0 = got
        spot = dl.c1515[i]
        atm = int(math.floor(spot / step + 0.5) * step)
        k0 = atm + p.get("offset", 0) * step * (1 if side == "CE" else -1)
        k, row = None, None
        for kk in (k0, k0 + step, k0 - step, k0 + 2 * step, k0 - 2 * step):
            row = tab.get((d, exp, kk, side))
            if row:
                k = kk
                break
        if row is None:
            i += 1
            continue
        raw = row[3]
        if raw * lot > p.get("max_cost", 1e12):
            i += 1
            continue
        stop = raw * (1 - p["stop"])
        exit_px, why, j = None, None, i
        for jj in range(i + 1, min(i + 60, len(days))):
            dd = days[jj]
            if dd > exp:
                break
            r = tab.get((dd, exp, k, side))
            if r is None:
                continue  # no trade that session: carried
            o, h, l, c, v = r
            if p.get("exit_open"):
                exit_px, why, j = o, "NEXT_OPEN", jj
                break
            if l <= stop:
                exit_px, why, j = min(o, stop), "STOP", jj
                break
            held = jj - i
            if sessions_left(days, jj, exp) <= p.get("exit_dte", 1):
                exit_px, why, j = c, "EXPIRY_WINDOW", jj
                break
            if held >= p.get("hold", 10):
                exit_px, why, j = c, "TIME", jj
                break
            rule = exit_rule(dl, jj, side, held, p)
            if rule:
                exit_px, why, j = c, rule, jj
                break
            j = jj
        if exit_px is None:
            last = None
            for jj in range(j, i, -1):
                last = tab.get((days[jj], exp, k, side))
                if last:
                    j = jj
                    break
            exit_px, why = (last[3], "DATA_END") if last else (raw, "DATA_END")
        entry = raw + costs.slip(raw)
        xpx = exit_px - costs.slip(exit_px)
        qty = lot
        gross = (xpx - entry) * qty
        ch = costs.order_charges(entry, qty, "BUY") + costs.order_charges(max(xpx, 0.0), qty, "SELL")
        trades.append(Trade(d, side, k, 1, qty, SIG, SIG, entry, xpx, why, gross, ch, gross - ch,
                            {"exit_day": days[j], "held": j - i, "left0": left0, "cost_rs": round(raw * lot)}))
        i = max(j, i) + 1
    return trades
