"""Robustness validation of the selected strategy (reads reports/winner.json by default).

Checks
------
1. Base case: in-sample, out-of-sample and full period; yearly table; bootstrap
   90% interval of the OOS profit factor; PF without the 3 best trades.
2. Parameter sensitivity: each parameter moved -20%, -10%, +10%, +20% on its
   own (integers rounded; top_k moved by one); plus 60 joint random draws with
   every parameter scaled by U(0.8, 1.2).
3. Cost stress: slippage 0.05% / 0.10% / 0.20% / 0.30% per side, Rs 20
   brokerage per order, and the lower STT that actually applies to ETFs.
4. Risk sizing: 1% / 1.5% / 2% of equity per trade.  The live default is the
   largest level whose IN-SAMPLE max drawdown is below 15% (else 1%).
5. Walk-forward: every year from 2016, re-select parameters with the same
   in-sample rule on all data before that year, trade the year, stitch.
6. Universe dropout: remove each ETF in turn (or vary the stock universe size).
7. Benchmark: NIFTYBEES buy-and-hold over the same windows.
8. Independent data (ETF strategies, if data/cache/bhavcopy_master.parquet is
   present): the same rules and parameters on NSE bhavcopy prices instead of
   Yahoo's, over the window both sources cover, next to the Yahoo run.

Usage::

    python -m research_loop.validate                       # the winner
    python -m research_loop.validate --strategy C --params '{"lookback":126,...}'
"""
from __future__ import annotations

import argparse
import copy
import itertools
import json
import os

import numpy as np
import pandas as pd

from backtest import engine, metrics
from backtest import validation as V
from config.settings import DEFAULT, Settings
from data import universe as U
from data.panel import build, for_strategy
from research_loop.run_research import select
from strategies import registry as R

KEYS = ("trades", "profit_factor", "win_rate", "max_dd", "cagr", "net_pnl")


def _row(label, mi, mo):
    return {"case": label, **{f"is_{k}": mi[k] for k in KEYS}, **{f"oos_{k}": mo[k] for k in KEYS}}


def _both(P, st, sp, settings=None, slippage=None):
    sig = st.signals(P)
    _, mi = V.run_window(P, st, sp.is_start, sp.is_end, settings, slippage, sig)
    _, mo = V.run_window(P, st, sp.oos_start, sp.oos_end, settings, slippage, sig)
    return mi, mo


def perturbations(cls, params, max_pos):
    out = []
    for k, v in params.items():
        if k == "top_k":
            cands = [v - 1, v + 1]
            cands = [c for c in cands if 1 <= c <= max_pos]
            out += [(f"{k}={c}", {**params, k: c}) for c in cands]
            continue
        for f in (0.8, 0.9, 1.1, 1.2):
            nv = v * f
            nv = int(round(nv)) if k in cls.INT_PARAMS else round(nv, 3)
            if nv != v:
                out.append((f"{k} x{f}", {**params, k: nv}))
    return out


def walk_forward(cls, P, settings, first_year=2016):
    keys = list(cls.GRID)
    combos = [dict(zip(keys, v)) for v in itertools.product(*(cls.GRID[k] for k in keys))]
    sigs = [(c, cls(**c).signals(P)) for c in combos]
    last = P.dates[-1].year
    picks, trades, rets, eqs = [], [], [], []
    for y in range(first_year, last + 1):
        tr_end = pd.Timestamp(f"{y - 1}-12-31")
        rows = []
        for c, sig in sigs:
            res = engine.run(P, sig, settings.data.backtest_start, tr_end, settings)
            m = metrics.summary(res)
            rows.append({**c, "is_trades": m["trades"], "is_profit_factor": m["profit_factor"], "is_max_dd": m["max_dd"]})
        g = pd.DataFrame(rows)
        yrs = (tr_end - pd.Timestamp(settings.data.backtest_start)).days / 365.25
        pick = select(g, keys, cls.GRID, min_trades=int(10 * yrs))
        if pick is None:
            picks.append({"year": y, "params": None})
            continue
        params = {k: (int(pick[k]) if k in cls.INT_PARAMS else float(pick[k])) for k in keys}
        sig = dict((tuple(c.items()), s) for c, s in sigs)[tuple(params.items())]
        res = engine.run(P, sig, f"{y}-01-01", f"{y}-12-31", settings)
        m = metrics.summary(res)
        picks.append({"year": y, "params": params, "trades": m["trades"], "pf": m["profit_factor"],
                      "ret": round(res.equity.iloc[-1] / res.capital - 1, 4)})
        trades.append(res.trades)
        eqs.append(res.equity / res.capital)
    tr = pd.concat(trades) if trades else pd.DataFrame(columns=["net"])
    chain = []
    level = 1.0
    for e in eqs:
        chain.append(e * level)
        level = float(e.iloc[-1] * level)
    curve = pd.concat(chain) if chain else pd.Series(dtype=float)
    gp, gl = tr.net[tr.net > 0].sum(), -tr.net[tr.net <= 0].sum()
    years = (curve.index[-1] - curve.index[0]).days / 365.25 if len(curve) else 1
    return {
        "years": picks,
        "trades": int(len(tr)),
        "profit_factor": round(float(gp / gl), 3) if gl > 0 else None,
        "cagr": round(float(level ** (1 / years) - 1), 4),
        "max_dd": round(float(-(curve / curve.cummax() - 1).min()), 4) if len(curve) else None,
    }


def benchmark(sp, settings):
    etf = build(tickers=[U.INDEX_ETF], settings=settings)
    c = pd.Series(etf.C[:, 0], index=etf.dates).dropna()
    out = {}
    for nm, a, b in (("is", sp.is_start, sp.is_end), ("oos", sp.oos_start, sp.oos_end)):
        x = c[(c.index >= a) & (c.index <= b)]
        yrs = (x.index[-1] - x.index[0]).days / 365.25
        out[nm] = {"cagr": round(float((x.iloc[-1] / x.iloc[0]) ** (1 / yrs) - 1), 4),
                   "max_dd": round(float(-(x / x.cummax() - 1).min()), 4)}
    return out


def plot(res_full, sp, path, title, bench=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    eq = res_full.equity
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(10, 6), sharex=True, gridspec_kw={"height_ratios": [3, 1]})
    a1.plot(eq.index, eq.values, color="#1f4e79", lw=1.4, label="strategy (Rs)")
    if bench is not None:
        b = bench.reindex(eq.index).ffill()
        a1.plot(b.index, b / b.iloc[0] * res_full.capital, color="#999999", lw=1.0, label="NIFTYBEES buy & hold")
    a1.axvspan(sp.oos_start, sp.oos_end, color="#e8f1e4", label="out-of-sample")
    a1.set_ylabel("equity (Rs)")
    a1.set_title(title)
    a1.legend(loc="upper left", frameon=False)
    dd = eq / eq.cummax() - 1
    a2.fill_between(dd.index, dd.values * 100, 0, color="#c0504d", alpha=0.6)
    a2.set_ylabel("drawdown %")
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def validate(name: str, params: dict, settings: Settings | None = None) -> dict:
    s = settings or DEFAULT
    cls = R.get(name)
    st = cls(**params)
    P = for_strategy(cls, s)
    stocks = build(settings=s)
    sp = V.split(stocks, s)
    rep: dict = {"strategy": cls.name, "title": cls.title, "params": params, "rules": st.rules(),
                 "split": {k: str(v.date()) for k, v in vars(sp).items()}}

    # 4. risk sizing (decided on IS only) -----------------------------------------------
    sizing = []
    for r in (0.01, 0.015, 0.02):
        ss = copy.deepcopy(s)
        ss.risk.risk_per_trade = r
        mi, mo = _both(P, st, sp, ss)
        sizing.append(_row(f"risk {r:.1%}", mi, mo))
    ok = [row for row in sizing if row["is_max_dd"] < 0.15]
    chosen_risk = float(ok[-1]["case"].split()[1].strip("%")) / 100 if ok else 0.01
    rep["sizing"] = sizing
    rep["chosen_risk"] = chosen_risk
    s = copy.deepcopy(s)
    s.risk.risk_per_trade = chosen_risk

    # 1. base case --------------------------------------------------------------------
    sig = st.signals(P)
    r_is, m_is = V.run_window(P, st, sp.is_start, sp.is_end, s, sig=sig)
    r_oos, m_oos = V.run_window(P, st, sp.oos_start, sp.oos_end, s, sig=sig)
    r_full, m_full = V.run_window(P, st, s.data.backtest_start, None, s, sig=sig)
    rep["base"] = {"is": m_is, "oos": m_oos, "full": m_full, "is_gates": V.gates(m_is), "oos_gates": V.gates(m_oos)}
    rep["bootstrap_pf_oos_5_50_95"] = V.bootstrap_pf(r_oos.trades)
    rep["bootstrap_pf_is_5_50_95"] = V.bootstrap_pf(r_is.trades)
    rep["yearly"] = metrics.yearly(r_full).reset_index().to_dict(orient="records")
    rep["exit_reasons_oos"] = r_oos.trades.reason.value_counts().to_dict()
    rep["by_symbol_full"] = r_full.trades.groupby("symbol").net.agg(["count", "sum"]).round(0).reset_index().to_dict(orient="records")
    os.makedirs(s.reports_dir, exist_ok=True)
    r_full.trades.to_csv(os.path.join(s.reports_dir, f"trades_{cls.name}.csv"), index=False)

    # 2. parameter sensitivity --------------------------------------------------------
    sens = [_row("chosen", m_is, m_oos)]
    for label, pp in perturbations(cls, params, s.risk.max_positions):
        mi, mo = _both(P, cls(**pp), sp, s)
        sens.append(_row(label, mi, mo))
    rep["sensitivity"] = sens
    rng = np.random.default_rng(11)
    joint = []
    for _ in range(60):
        pp = {}
        for k, v in params.items():
            if k == "top_k":
                pp[k] = v
            else:
                nv = v * rng.uniform(0.8, 1.2)
                pp[k] = int(round(nv)) if k in cls.INT_PARAMS else nv
        mi, mo = _both(P, cls(**pp), sp, s)
        joint.append(_row("joint", mi, mo))
    j = pd.DataFrame(joint)
    rep["joint_perturbation"] = {
        "draws": len(j),
        "is_pf_min_median_max": [round(float(f(j.is_profit_factor)), 3) for f in (np.min, np.median, np.max)],
        "oos_pf_min_median_max": [round(float(f(j.oos_profit_factor)), 3) for f in (np.min, np.median, np.max)],
        "share_oos_pass_all_gates": round(float(((j.oos_profit_factor > 1.3) & (j.oos_trades >= 60) & (j.oos_max_dd < 0.2)).mean()), 3),
        "share_is_and_oos_pf_gt_1_3": round(float(((j.is_profit_factor > 1.3) & (j.oos_profit_factor > 1.3)).mean()), 3),
    }

    # 3. cost stress --------------------------------------------------------------------
    stress = []
    for sl in (0.0005, 0.001, 0.002, 0.003):
        mi, mo = _both(P, st, sp, s, slippage=sl)
        stress.append(_row(f"slippage {sl:.2%}/side", mi, mo))
    sb = copy.deepcopy(s)
    sb.costs.delivery_brokerage_per_order = 20.0
    mi, mo = _both(P, st, sp, sb)
    stress.append(_row("Rs 20 brokerage per order", mi, mo))
    if getattr(cls, "PANEL", "stocks") == "etf":
        se = copy.deepcopy(s)
        se.costs.stt_delivery_pct = 0.00001 / 2   # ETFs: 0.001% on sell (equity ETFs), nil on buy / gold / intl
        mi, mo = _both(P, st, sp, se)
        stress.append(_row("actual ETF STT (~0.001% sell)", mi, mo))
    rep["cost_stress"] = stress

    # 5. walk-forward -------------------------------------------------------------------
    rep["walk_forward"] = walk_forward(cls, P, s)

    # 6. universe dropout ---------------------------------------------------------------
    drop = []
    if getattr(cls, "PANEL", "stocks") == "etf":
        from strategies.etf_dual_momentum import RISK_ETFS
        for e in RISK_ETFS:
            Pd = build(tickers=[t for t in U.etf_tickers() if not t.startswith(e + ".")], settings=s)
            mi, mo = _both(Pd, st, sp, s)
            drop.append(_row(f"without {e}", mi, mo))
    else:
        for n in (40, 100):
            Pd = build(settings=s, top_n=n)
            mi, mo = _both(Pd, st, sp, s)
            drop.append(_row(f"universe top {n}", mi, mo))
    rep["universe"] = drop

    # 8. independent data source (NSE bhavcopy) ----------------------------------------
    rep["independent_data"] = independent_data(cls, st, s)

    # 7. benchmark + plot ---------------------------------------------------------------
    rep["benchmark_niftybees"] = benchmark(sp, s)
    etf = build(tickers=[U.INDEX_ETF], settings=s)
    plot(r_full, sp, os.path.join(s.reports_dir, f"equity_{cls.name}.png"),
         f"{cls.name} {params} | Rs 50,000 start, all charges", pd.Series(etf.C[:, 0], index=etf.dates))
    with open(os.path.join(s.reports_dir, f"validation_{cls.name}.json"), "w") as f:
        json.dump(rep, f, indent=1, default=str)
    write_md(rep, os.path.join(s.reports_dir, f"validation_{cls.name}.md"))
    return rep


def independent_data(cls, st, s) -> dict | None:
    """Run the strategy on NSE bhavcopy prices and on Yahoo prices over the same window."""
    from data import bhavcopy as B

    if getattr(cls, "PANEL", "stocks") != "etf" or not B.available(s.cache_dir):
        return None
    Pb = build(tickers=U.etf_tickers(), settings=s, loader=B.load)
    Py = build(tickers=U.etf_tickers(), settings=s)
    # first day on which every risk ETF in the bhavcopy panel has a year of history
    start = Pb.dates[min(s.data.min_history + 5, len(Pb.dates) - 1)]
    end = Pb.dates[np.flatnonzero(np.isfinite(Pb.C).any(axis=1))[-1]]
    out = {"window": [str(start.date()), str(end.date())], "cross_check": B.cross_check(cache_dir=s.cache_dir).to_dict(orient="records")}
    for nm, P in (("nse_bhavcopy", Pb), ("yahoo", Py)):
        res, m = V.run_window(P, st, start, end, s)
        out[nm] = {k: m[k] for k in ("trades", "profit_factor", "win_rate", "max_dd", "cagr", "net_pnl")}
        out[nm]["trade_list"] = res.trades[["symbol", "entry_date", "exit_date"]].astype(str).values.tolist()
    a = {tuple(x) for x in out["nse_bhavcopy"].pop("trade_list")}
    b = {tuple(x) for x in out["yahoo"].pop("trade_list")}
    out["identical_trades"] = len(a & b)
    out["only_nse"], out["only_yahoo"] = len(a - b), len(b - a)
    return out


def _table(rows, cols=("trades", "profit_factor", "max_dd", "cagr")):
    head = "| Case | " + " | ".join(f"IS {c}" for c in cols) + " | " + " | ".join(f"OOS {c}" for c in cols) + " |"
    sep = "|---|" + "---:|" * (2 * len(cols))
    out = [head, sep]
    for r in rows:
        def f(k):
            v = r[k]
            if k.endswith(("max_dd", "cagr", "win_rate")):
                return f"{v:.1%}"
            if k.endswith("profit_factor"):
                return f"{v:.2f}"
            return f"{v:,.0f}" if isinstance(v, (int, float)) else str(v)
        out.append(f"| {r['case']} | " + " | ".join(f(f"is_{c}") for c in cols) + " | " + " | ".join(f(f"oos_{c}") for c in cols) + " |")
    return "\n".join(out)


def write_md(rep, path):
    b = rep["base"]
    L = [f"# Validation: {rep['strategy']}", "", f"**Rules.** {rep['rules']}", "",
         f"Params {rep['params']}; risk per trade {rep['chosen_risk']:.1%} (largest of 1/1.5/2% with in-sample max DD < 15%).",
         f"Split: IS {rep['split']['is_start']} - {rep['split']['is_end']}, OOS {rep['split']['oos_start']} - {rep['split']['oos_end']}.", "",
         "## Base case", "", "| Window | Trades | PF | PF ex top-3 | Win % | Max DD | CAGR | CAGR + idle cash @5% | Net P&L | Post-tax net | Sharpe | Exposure |",
         "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for nm in ("is", "oos", "full"):
        m = b[nm]
        L.append(f"| {nm.upper()} | {m['trades']} | {m['profit_factor']:.2f} | {m['pf_ex_top3']:.2f} | {m['win_rate']:.0%} | "
                 f"{m['max_dd']:.1%} | {m['cagr']:.1%} | {m['cagr_idle_cash_5pct']:.1%} | {m['net_pnl']:,.0f} | {m['post_tax_net']:,.0f} | {m['sharpe']} | {m['exposure']:.0%} |")
    L += ["", f"Gates IS {b['is_gates']} | OOS {b['oos_gates']}",
          f"Bootstrap PF 5/50/95%: IS {rep['bootstrap_pf_is_5_50_95']}, OOS {rep['bootstrap_pf_oos_5_50_95']}",
          f"NIFTYBEES buy & hold: {rep['benchmark_niftybees']}", "",
          "## Risk sizing", "", _table(rep["sizing"]), "",
          "## Parameter sensitivity (one at a time)", "", _table(rep["sensitivity"]), "",
          f"Joint +/-20% random perturbation: {rep['joint_perturbation']}", "",
          "## Cost stress", "", _table(rep["cost_stress"]), "",
          "## Universe", "", _table(rep["universe"]), "",
          "## Walk-forward (yearly re-selection on prior data only)", "",
          f"Stitched: {rep['walk_forward']['trades']} trades, PF {rep['walk_forward']['profit_factor']}, "
          f"CAGR {rep['walk_forward']['cagr']:.1%}, max DD {rep['walk_forward']['max_dd']:.1%}", "",
          "| Year | Params chosen | Trades | PF | Return |", "|---|---|---:|---:|---:|"]
    for y in rep["walk_forward"]["years"]:
        L.append(f"| {y['year']} | {y.get('params')} | {y.get('trades', '-')} | {y.get('pf', '-')} | {y.get('ret', '-')} |")
    L += ["", "## Yearly (full period)", "",
          "Trades / Net / PF count trades closed in the year; Return is the mark-to-market change in equity.", "",
          "| Year | Trades | Net (Rs) | PF | Return |", "|---|---:|---:|---:|---:|"]
    for y in rep["yearly"]:
        L.append(f"| {y['year']} | {int(y['trades'])} | {y['net']:,.0f} | {y['pf']} | {y['return']:.1%} |")
    ind = rep.get("independent_data")
    if ind:
        L += ["", f"## Independent data: NSE bhavcopy vs Yahoo ({ind['window'][0]} - {ind['window'][1]})", "",
              "| Source | Trades | PF | Win % | Max DD | CAGR | Net P&L |", "|---|---:|---:|---:|---:|---:|---:|"]
        for nm in ("nse_bhavcopy", "yahoo"):
            m = ind[nm]
            L.append(f"| {nm} | {m['trades']} | {m['profit_factor']:.2f} | {m['win_rate']:.0%} | {m['max_dd']:.1%} | "
                     f"{m['cagr']:.1%} | {m['net_pnl']:,.0f} |")
        L += ["", f"Same trade (symbol, entry, exit) in both: {ind['identical_trades']}; only NSE {ind['only_nse']}; "
                  f"only Yahoo {ind['only_yahoo']}.", "", "| ETF | Days | Close within 0.5% | Worst gap |", "|---|---:|---:|---:|"]
        for c in ind["cross_check"]:
            if c.get("days"):
                L.append(f"| {c['ticker']} | {c['days']} | {c['within_tol']:.2%} | {c['worst_dev']:.2%} ({c['worst_day']}) |")
    L += ["", f"Exit reasons (OOS): {rep['exit_reasons_oos']}", "", f"![equity](equity_{rep['strategy']}.png)", ""]
    with open(path, "w") as f:
        f.write("\n".join(L))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--strategy", default=None)
    ap.add_argument("--params", default=None, help="JSON dict of parameters")
    a = ap.parse_args()
    if a.strategy:
        name, params = a.strategy, json.loads(a.params) if a.params else R.get(a.strategy).PARAMS
    else:
        w = json.load(open(os.path.join(DEFAULT.reports_dir, "winner.json")))
        name, params = w["strategy"], w["params"]
    rep = validate(name, params)
    print(open(os.path.join(DEFAULT.reports_dir, f"validation_{R.get(name).name}.md")).read())


if __name__ == "__main__":
    main()
