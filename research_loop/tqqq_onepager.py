"""One-page PDF of the TQQQ 30% volatility-target trading rules.

Run: PYTHONPATH=. python -m research_loop.tqqq_onepager   (then the node step printed at the end renders the PDF)
"""
from __future__ import annotations

import os
import subprocess

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from research_loop.minute_study import AXIS, GRID, INK, INK2  # noqa: E402

OUT = "reports/search/lockbox"
STRAT_C, BH_C = "#257de0", "#f47230"
SPANS = [("2010-03-12", "2022-12-31", "design 2010–22"), ("2023-01-01", "2025-12-31", "validation 2023–25"),
         ("2026-01-01", "2026-11-30", "2026 unseen")]


def series():
    d = pd.read_csv(f"{OUT}/daily_returns.csv", index_col=0, parse_dates=True)["G1 TQQQ vol target 30%"].dropna()
    d = d["2010-03-15":"2026-11-30"]
    px = pd.read_parquet("data/cache/lockbox/global/TQQQ.parquet").adj
    fx = pd.read_parquet("data/cache/lockbox/global/INR_X.parquet").close
    idx = d.index
    bh = (px.reindex(idx).ffill() * fx.reindex(idx).ffill()).pct_change().fillna(0.0)
    return d, bh


def chart(d, bh):
    eq, eb = 50_000 * (1 + d).cumprod(), 50_000 * (1 + bh).cumprod()
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(6.4, 4.6), dpi=200, sharex=True,
                                 gridspec_kw={"height_ratios": [2.2, 1], "hspace": 0.28})
    for ax in (a1, a2):
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
        for s in ("left", "bottom"):
            ax.spines[s].set_color(AXIS)
        ax.tick_params(colors=INK2, labelsize=7.5)
        ax.grid(axis="y", color=GRID, lw=0.7)
        ax.set_axisbelow(True)
        for i, (a, b, _) in enumerate(SPANS):
            if i:
                ax.axvspan(pd.Timestamp(a), pd.Timestamp(b), color=("#f0f0f0", "#dedede")[i - 1], lw=0, zorder=0)
    a1.plot(eb.index, eb, color=BH_C, lw=1.3, label="Buy and hold TQQQ")
    a1.plot(eq.index, eq, color=STRAT_C, lw=2, label="Volatility-target rule")
    a1.set_yscale("log")
    a1.yaxis.set_major_formatter(matplotlib.ticker.FuncFormatter(
        lambda v, _: f"Rs {v / 1e5:.0f}L" if v >= 1e5 else f"Rs {v / 1e3:.0f}k"))
    a1.set_title("Rs 50,000 invested in March 2010 (INR, log scale)", loc="left", fontsize=8.5, color=INK, fontweight="bold")
    a1.annotate(f"Rs {eq.iloc[-1] / 1e5:.0f}L", (eq.index[-1], eq.iloc[-1]), xytext=(3, -2), textcoords="offset points",
                fontsize=7, color=INK, va="center")
    a1.annotate(f"Rs {eb.iloc[-1] / 1e5:.0f}L", (eb.index[-1], eb.iloc[-1]), xytext=(3, 0), textcoords="offset points",
                fontsize=7, color=INK, va="center")
    a1.legend(frameon=False, fontsize=7, loc="upper left")
    for (a, b, _), lab in zip(SPANS, ["design", "valid.", "2026"]):
        x = pd.Timestamp(a) + (pd.Timestamp(b) - pd.Timestamp(a)) / 2
        a1.text(x, 0.03, lab, transform=a1.get_xaxis_transform(), ha="center", fontsize=6.5, color=INK2)
    dd, db = eq / eq.cummax() - 1, eb / eb.cummax() - 1
    a2.plot(db.index, db, color=BH_C, lw=1.0)
    a2.plot(dd.index, dd, color=STRAT_C, lw=1.6)
    a2.yaxis.set_major_formatter(matplotlib.ticker.PercentFormatter(1.0, decimals=0))
    a2.set_ylim(-0.85, 0.02)
    a2.set_title("Drawdown from previous peak", loc="left", fontsize=8.5, color=INK, fontweight="bold")
    a2.annotate(f"rule {dd.min():.0%}".replace("-", "−"), (dd.idxmin(), dd.min()), xytext=(-150, -10), textcoords="offset points",
                fontsize=7, color=INK, arrowprops={"arrowstyle": "-", "color": INK2, "lw": 0.6})
    a2.annotate(f"buy and hold {db.min():.0%}".replace("-", "−"), (db.idxmin(), db.min()), xytext=(-150, -3), textcoords="offset points",
                fontsize=7, color=INK, arrowprops={"arrowstyle": "-", "color": INK2, "lw": 0.6})
    fig.savefig(f"{OUT}/tqqq_onepager_chart.png", bbox_inches="tight")
    plt.close(fig)
    return eq, eb, dd, db


def pc(x):
    return ("0%" if abs(x) < 0.005 else f"{x:.0%}").replace("-", "−")


def stats(r):
    eq = (1 + r).cumprod()
    yrs = (r.index[-1] - r.index[0]).days / 365.25
    return eq.iloc[-1] ** (1 / yrs) - 1, (eq / eq.cummax() - 1).min()


def html(d, bh, eq, eb, dd, db):
    y = (1 + d).groupby(d.index.year).prod() - 1
    yb = (1 + bh).groupby(bh.index.year).prod() - 1
    per = []
    for a, b, lab in SPANS:
        c1, d1 = stats(d[a:b])
        c2, d2 = stats(bh[a:b])
        if lab == "2026 unseen":
            c1, c2 = (1 + d[a:b]).prod() - 1, (1 + bh[a:b]).prod() - 1
            lab = "2026 to 30 Nov (unseen)"
        per.append(f"<tr><td>{lab}</td><td><b>{pc(c1)}</b></td><td>{pc(d1)}</td><td>{pc(c2)}</td><td>{pc(d2)}</td></tr>")
    yrs = list(y.index)
    half = (len(yrs) + 1) // 2

    def ycell(k):
        lab = f"{k}" + (" (Mar–)" if k == 2010 else " (–Nov)" if k == 2026 else "")
        cls = " class='neg'" if y[k] < 0 else ""
        return f"<td>{lab}</td><td{cls}><b>{pc(y[k])}</b></td><td>{pc(yb[k])}</td>"
    yrows = "".join(f"<tr>{ycell(yrs[i])}{ycell(yrs[i + half]) if i + half < len(yrs) else '<td></td><td></td><td></td>'}</tr>"
                    for i in range(half))
    c_all, _ = stats(d)

    def tile(lab, val, sub):
        return f"<div class='tile'><div class='lab'>{lab}</div><div class='val'>{val}</div><div class='sub'>{sub}</div></div>"
    tiles = "".join([
        tile("Long-run return", f"{c_all:.0%}/yr", "Mar 2010 – Nov 2026, INR"),
        tile("Design period", "28%/yr", "2010–22, rules chosen here"),
        tile("Worst drawdown", pc(dd.min()), f"Dec 2022 · buy-and-hold TQQQ {pc(db.min())}"),
        tile("2026 (never seen)", "+13.6%", "Jan–Nov · drawdown −29% · PF 1.24"),
        tile("This week's target", "24.5%", "TQQQ · 75.5% BIL · from Fri 4 Dec"),
    ])
    return f"""<!DOCTYPE html><html><head><meta charset='utf-8'><title>TQQQ volatility-target rules: one page</title><style>
@page {{ size: A4; margin: 10mm 11mm; }}
* {{ box-sizing: border-box; }}
body {{ font-family: Inter, system-ui, sans-serif; color:#191919; font-size: 8.1pt; line-height: 1.35; margin:0; }}
.head {{ display:flex; justify-content:space-between; align-items:flex-end; border-bottom:2.5px solid #191919; padding-bottom:5pt; }}
h1 {{ font-size: 16pt; margin:0; }}
.meta {{ color:#5c5c5c; font-size:7.4pt; text-align:right; white-space:nowrap; padding-left:10pt; }}
.verdict {{ background:#f4f7fb; border-left:4px solid #1b64be; padding:5pt 8pt; margin:6pt 0; font-size:8.2pt; }}
.tiles {{ display:grid; grid-template-columns: repeat(5, 1fr); gap:6pt; margin: 6pt 0 4pt; }}
.tile {{ border:1px solid #e2e2e2; border-radius:6px; padding:4pt 6pt; }}
.lab {{ color:#5c5c5c; font-size:6.8pt; text-transform:uppercase; letter-spacing:.04em; }}
.val {{ font-size:14pt; font-weight:700; margin:1pt 0; white-space:nowrap; }}
.sub {{ color:#5c5c5c; font-size:6.6pt; }}
img {{ width:100%; display:block; }}
.grid2 {{ display:grid; grid-template-columns: 1fr 1fr; gap: 12pt; }}
h2 {{ font-size:8.8pt; margin:6pt 0 3pt; text-transform:uppercase; letter-spacing:.04em; color:#1b64be; }}
ol {{ margin:0; padding-left: 13pt; }} ol li {{ margin: 0 0 3.4pt; }}
ul {{ margin:0; padding-left: 12pt; }} ul li {{ margin: 0 0 3pt; }}
.formula {{ font-family: 'JetBrains Mono', ui-monospace, monospace; background:#f6f6f6; border-radius:4px; padding:1pt 4pt; white-space:nowrap; }}
.box {{ border:1.5px solid #191919; border-radius:6px; padding:5pt 8pt; margin-top:5pt; }}
table {{ border-collapse:collapse; width:100%; font-variant-numeric: tabular-nums; }}
th {{ text-align:left; color:#5c5c5c; font-weight:600; border-bottom:1.3px solid #191919; padding:1.6pt 4pt; font-size:7pt; }}
td {{ border-bottom:1px solid #ececec; padding:1.6pt 4pt; font-size:7.7pt; }}
td:not(:first-child):not(:nth-child(4)), th:not(:first-child):not(:nth-child(4)) {{ text-align:right; white-space:nowrap; }}
.yt td:nth-child(4), .yt th:nth-child(4) {{ padding-left:12pt; }}
.yt td:nth-child(4) {{ text-align:left; }}
.pt td:nth-child(4), .pt th:nth-child(4) {{ text-align:right; }}
.neg {{ color:#c0392b; }}
.foot {{ color:#7a7a7a; font-size:6.4pt; margin-top:5pt; border-top:1px solid #e2e2e2; padding-top:3pt; }}
</style></head><body>
<div class='head'><div><h1>TQQQ 30% volatility target: trading rules</h1>
<div style='color:#5c5c5c;margin-top:2pt'>Weekly · US-listed ETFs via LRS · Rs 50,000 · backtest Mar 2010 – Nov 2026 in INR, after 0.15% per trade, before Indian tax and remittance costs</div></div>
<div class='meta'>Prepared<br><b>6 Dec 2026</b><br>signal: Fri 4 Dec close</div></div>
<div class='verdict'><b>What to expect:</b> about 25–30% a year with drawdowns of 30–35%, flat years, and one bad year in every five to ten (2022: −30%).
It is <b>not</b> a 50%-a-year strategy: 2023–25 made 52% a year, but the rules earned 28% a year over 2010–22 and +13.6% in 2026, which no search agent saw.<br>Buy-and-hold TQQQ made more over the full period (Rs 50k → Rs 199L) but fell 80% in 2022; the rule gives up return for a drawdown you can sit through.</div>
<div class='tiles'>{tiles}</div>
<div class='grid2'>
<div>
<h2>Hold</h2>
<ul><li><b>TQQQ</b>, ProShares UltraPro QQQ: 3× the Nasdaq-100's daily return.</li>
<li><b>BIL</b>, SPDR 1–3 Month T-Bill ETF, for the rest of the money. If your broker charges per order, hold cash instead of BIL.</li></ul>
<h2>Rules, once a week</h2>
<ol>
<li><b>When:</b> after Friday's US close (Saturday morning IST). If Friday is a US holiday, use that week's last trading day.</li>
<li><b>Volatility:</b> take TQQQ's last <b>20 daily close-to-close returns</b>, Friday's included. Then <span class='formula'>vol = STDEV.S(returns) × √252</span>, where √252 ≈ 15.87.</li>
<li><b>Target TQQQ share:</b> <span class='formula'>w = min(100%, 30% ÷ vol)</span>. Put the rest in BIL. Never short, never borrow.<br>
<span style='color:#5c5c5c'>Example: vol 60% gives w = 50%. Vol 25% gives w = 100% (the cap).</span></li>
<li><b>Band:</b> work out your current TQQQ share = TQQQ ÷ (TQQQ + BIL + cash). If it is within <b>5 percentage points</b> of w, do nothing this week. Otherwise trade back to exactly w.</li>
<li><b>Execute at Monday's US close:</b> about 2:30 am IST in winter, 1:30 am IST in summer. Use a market-on-close order, or a market order in the last 15–30 minutes. Buy or sell TQQQ, and do the opposite in BIL.</li>
<li><b>Nothing else:</b> no stop-loss, no profit target, no overrides. Cutting the position when volatility is high is the risk control.</li>
</ol>
<div class='box'><b>This week:</b> 20-day vol is 122.5%, so w = <b>24.5%</b>. On Rs 50,000 (about $540 at 92.96 INR/USD), buy about <b>$132 of TQQQ (2.68 shares)</b> and <b>about $405 of BIL</b> at Monday 7 Dec's close.
Script for later weeks: <span class='formula'>python -m research_loop.tqqq_signal</span></div>
<h2>Before you start</h2>
<ul>
<li><b>Platform:</b> an LRS-funded US brokerage account that allows <b>leveraged ETFs</b> and <b>fractional shares</b>. One TQQQ share is about 9% of the account.</li>
<li><b>Fees:</b> avoid per-order fees. At $1 an order, the 2010–22 return falls from 29% to 24% a year.</li>
<li><b>Moving money:</b> bank fees and the forex markup cost about 1–2% for the round trip. No TCS below Rs 10 lakh a year.</li>
<li><b>Tax:</b> gains on US ETFs held under 24 months are taxed at your slab rate. Declare the holdings in Schedule FA. Check with a CA.</li>
<li><b>Wipe-out risk:</b> TQQQ resets daily, so a 33%+ one-day Nasdaq-100 fall would wipe it out. The volatility rule shrinks your exposure but cannot prevent that.</li>
</ul>
</div>
<div>
<img src='tqqq_onepager_chart.png'>
<h2>By period (INR)</h2>
<table class='pt'><tr><th>Period</th><th>Rule /yr</th><th>Max DD</th><th>Buy &amp; hold TQQQ /yr</th><th>Max DD</th></tr>{''.join(per)}</table>
<h2>Year by year (INR)</h2>
<table class='yt'><tr><th>Year</th><th>Rule</th><th>TQQQ</th><th>Year</th><th>Rule</th><th>TQQQ</th></tr>{yrows}</table>
<div style='color:#5c5c5c;margin-top:3pt;font-size:6.8pt'>About 24 rebalances a year with the 5-point band, 46 without. The band was tested on all three periods and cost no return (2010–22: 28.8% vs 28.7%; 2023–25: 55.2% vs 52.7%; 2026: 13.7% vs 13.1%).</div>
</div></div>
<div class='foot'>Backtest: adjusted daily closes (Yahoo). Signal at Friday's close, traded at the next trading day's close; returns in INR via USDINR; 0.10% cost plus 0.05% slippage per side.
The rule was chosen from 588 global-ETF configurations on 2010–22 data, then checked on 2023–25 and run once on Jan–Nov 2026. Past results are not a forecast. Research only, not investment advice.</div>
</body></html>"""


def main():
    d, bh = series()
    eq, eb, dd, db = chart(d, bh)
    path = f"{OUT}/TQQQ_rules_one_pager.html"
    open(path, "w").write(html(d, bh, eq, eb, dd, db))
    js = (f"const {{chromium}}=require('playwright');(async()=>{{const b=await chromium.launch();const p=await b.newPage();"
          f"await p.goto('file://{os.path.abspath(path)}');await p.pdf({{path:'{os.path.abspath(OUT)}/TQQQ_rules_one_pager.pdf',"
          f"format:'A4',printBackground:true,preferCSSPageSize:true}});"
          f"await p.setViewportSize({{width:794,height:1123}});await p.screenshot({{path:'/tmp/claude-0/s/413684048412/scratchpad/tqqq_1p.png',fullPage:true}});"
          f"await b.close();}})();")
    subprocess.run(["node", "-e", js], check=True)
    print("wrote", path.replace(".html", ".pdf"))


if __name__ == "__main__":
    main()
