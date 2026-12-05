"""Candidate tickers (Yahoo Finance ``.NS`` symbols).

Survivorship bias control
-------------------------
Using today's NIFTY 100 list for a 2011-2026 backtest would only trade the
companies that later became large, which inflates results.  So the candidate
list below is deliberately broad: today's NIFTY 100 **plus** names that were
in the NIFTY 50 / NIFTY Next 50 at some point since 2009 and later fell out
(PSU banks, telecom, infra, pharma, etc.).  On every day the backtester then
keeps only the ``universe_top_n`` most liquid names by trailing 60-day median
traded value, computed from data available up to that day.  A stock that is
small today was illiquid (and so excluded) in the years it was small, and a
stock that collapsed is traded while it was large.

Residual bias: companies that were delisted or merged and that Yahoo no longer
serves (e.g. HDFC Ltd, DHFL, Ranbaxy, Cairn India, Jaiprakash Associates)
cannot be downloaded.  Renamed companies are listed under today's symbol
(TATAMOTORS -> TMPV, MCDOWELL-N -> UNITDSPR, GMRINFRA -> GMRAIRPORT,
LTIM -> LTM, AMARAJABAT -> ARE&M, IBREALEST -> EMBDL); Yahoo keeps their
full history under the new symbol.  The stock strategies all failed the gates
even with this (upward) residual bias, so it did not affect the selection.  The
selected strategy trades ETFs, which do not suffer from survivorship; its
prices are cross-checked against the official NSE bhavcopy
(``python -m data.bhavcopy``) and it is re-run on bhavcopy prices in
``research_loop.validate``.
"""
from __future__ import annotations

INDEX = "^NSEI"          # NIFTY 50 index: regime filter
INDEX_ETF = "NIFTYBEES.NS"

# NIFTY 100 constituents (2025-26) -------------------------------------------------
NIFTY100_CURRENT = [
    "ADANIENT", "ADANIPORTS", "APOLLOHOSP", "ASIANPAINT", "AXISBANK", "BAJAJ-AUTO",
    "BAJFINANCE", "BAJAJFINSV", "BEL", "BHARTIARTL", "CIPLA", "COALINDIA", "DRREDDY",
    "EICHERMOT", "ETERNAL", "GRASIM", "HCLTECH", "HDFCBANK", "HDFCLIFE", "HINDALCO",
    "HINDUNILVR", "ICICIBANK", "INDIGO", "INFY", "ITC", "JIOFIN", "JSWSTEEL",
    "KOTAKBANK", "LT", "M&M", "MARUTI", "MAXHEALTH", "NESTLEIND", "NTPC", "ONGC",
    "POWERGRID", "RELIANCE", "SBILIFE", "SBIN", "SHRIRAMFIN", "SUNPHARMA", "TCS",
    "TATACONSUM", "TMPV", "TATASTEEL", "TECHM", "TITAN", "TRENT", "ULTRACEMCO",
    "WIPRO",
    # NIFTY Next 50
    "ABB", "ADANIENSOL", "ADANIGREEN", "ADANIPOWER", "AMBUJACEM", "BAJAJHLDNG",
    "BANKBARODA", "BPCL", "BOSCHLTD", "BRITANNIA", "CANBK", "CGPOWER", "CHOLAFIN",
    "DABUR", "DIVISLAB", "DLF", "DMART", "GAIL", "GODREJCP", "HAL", "HAVELLS",
    "HINDZINC", "HYUNDAI", "ICICIGI", "ICICIPRULI", "INDHOTEL", "IOC", "IRFC",
    "JINDALSTEL", "JSWENERGY", "LICI", "LODHA", "MOTHERSON", "NAUKRI",
    "PFC", "PIDILITIND", "PNB", "RECLTD", "SHREECEM", "SIEMENS", "SOLARINDS",
    "SWIGGY", "TATAPOWER", "TORNTPHARM", "TVSMOTOR", "UNITDSPR", "VBL", "VEDL",
    "ZYDUSLIFE", "BAJAJHFL",
]

# Former NIFTY 50 / Next 50 members since 2009 that Yahoo still serves --------------
FORMER_LARGE_CAPS = [
    "HEROMOTOCO", "INDUSINDBK", "UPL", "ZEEL", "YESBANK", "BHEL", "LUPIN",
    "AUROPHARMA", "IDEA", "ACC", "HINDPETRO", "SAIL", "NMDC", "IDFCFIRSTB",
    "TATACOMM", "BIOCON", "GLENMARK", "UBL",
    "COLPAL", "MARICO", "BERGEPAINT", "OFSS", "PETRONET", "CONCOR",
    "EXIDEIND", "ASHOKLEY", "BHARATFORG", "CUMMINSIND", "TATACHEM", "RELINFRA",
    "RPOWER", "UNIONBANK", "IDBI", "GMRAIRPORT",
    "SUZLON", "EMBDL", "SAMMAANCAP", "LICHSGFIN", "MPHASIS", "MRF", "PAGEIND",
    "MUTHOOTFIN", "BANDHANBNK", "GODREJPROP", "SRF", "PIIND", "NHPC", "OIL",
    "INDUSTOWER", "APOLLOTYRE", "BALKRISIND", "ESCORTS", "MFSL", "TORNTPOWER",
    "JUBLFOOD", "ARE&M", "CASTROLIND", "DISHTV", "TATAELXSI", "IGL",
    "RBLBANK", "FEDERALBNK", "VOLTAS", "BATAINDIA", "SBICARD", "HDFCAMC",
    "NAVINFLUOR", "DIXON", "POLYCAB", "PERSISTENT", "COFORGE", "ABCAPITAL",
    "LTM", "TMCV",
]

ETFS = ["NIFTYBEES", "JUNIORBEES", "BANKBEES", "GOLDBEES", "MON100", "LIQUIDBEES"]


def stock_tickers() -> list[str]:
    seen, out = set(), []
    for s in NIFTY100_CURRENT + FORMER_LARGE_CAPS:
        if s not in seen:
            seen.add(s)
            out.append(s + ".NS")
    return out


def etf_tickers() -> list[str]:
    return [s + ".NS" for s in ETFS]


def all_tickers() -> list[str]:
    return stock_tickers() + etf_tickers() + [INDEX]
