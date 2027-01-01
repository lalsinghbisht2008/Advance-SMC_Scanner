"""Structure charts on demand: used by `run.py map` and the Telegram listener (`run.py bot`)."""
from __future__ import annotations

import re
from typing import Optional

import pandas as pd

from . import config as C

# history fetched (days): long enough that the walker sees the swing lows/BOS that still matter
TF_DAYS = {"1d": 400, "4h": 365, "2h": 200, "1h": 150, "30m": 80, "15m": 45, "5m": 15, "1m": 5}
# bars drawn per chart (structure is always computed on the full history)
TF_BARS = {"1d": 140, "4h": 130, "2h": 140, "1h": 210, "30m": 180, "15m": 200, "5m": 200, "1m": 220}
DEFAULT_TFS = ["1d", "4h", "1h", "15m", "1m"]
SETUP_TFS = ["1d", "4h", "1h"]        # extra structure charts sent with every setup alert (15m + 1m are in the main image)
_TF_RE = re.compile(r"^\d+[mhd]$", re.I)


ALIASES = {"HDFC": "HDFCBANK", "ICICI": "ICICIBANK", "KOTAK": "KOTAKBANK", "AXIS": "AXISBANK", "BAJAJFIN": "BAJAJFINSV",
           "NIFTY50": "NIFTY", "BANKNIFTY50": "BANKNIFTY", "BITCOIN": "BTCUSDT", "BTC": "BTCUSDT", "ETH": "ETHUSDT",
           "SOL": "SOLUSDT", "GOLD": "GOLD", "XAU": "XAUUSD", "XAG": "XAGUSD"}


def detect_market(sym: str) -> str:
    sym = sym.upper()
    if sym in C.INDEX_WATCHLIST or sym == "FINNIFTY":
        return "index"
    if sym.endswith(("USDT", "USDC")):
        return "crypto"
    if sym in C.FOREX_WATCHLIST or (len(sym) == 6 and sym.endswith(("USD", "JPY", "GBP", "EUR", "AUD", "CAD", "CHF"))):
        return "forex"
    if sym in C.MCX_WATCHLIST:
        return "mcx"
    return "india"


def parse_message(text: str) -> tuple:
    """'/map nifty 4h 1h' | 'BPCL' | 'btcusdt 15m' -> (command, symbols, tfs).  command in map|help|none."""
    toks = text.replace(",", " ").split()
    if not toks:
        return "none", [], []
    first = toks[0].lower().split("@")[0]
    if first in ("/start", "/help", "help"):
        return "help", [], []
    if first in ("/map", "/structure", "/s"):
        toks = toks[1:]
    elif first.startswith("/"):
        return "none", [], []
    tfs = [t.lower() for t in toks if _TF_RE.match(t)]
    syms = [t.upper() for t in toks if not _TF_RE.match(t) and re.match(r"^[A-Za-z0-9&\-]{2,20}$", t)]
    if not syms:
        return "none", [], []
    return "map", syms[:4], tfs or DEFAULT_TFS


def charts_for(symbol: str, tfs: list, now: Optional[pd.Timestamp] = None, providers: Optional[dict] = None) -> list:
    """[{'tf', 'png', 'log', 'err'}] one per timeframe.  Never raises."""
    symbol = ALIASES.get(symbol.upper(), symbol.upper())
    try:
        from .chart import render_tf
        from .providers import get_provider
        from .utils import drop_unclosed
    except Exception as e:                       # e.g. matplotlib not installed in this python
        return [dict(tf=t, png=None, log=[], err=f"{type(e).__name__}: {e}") for t in tfs]
    now = pd.Timestamp.now(tz="UTC") if now is None else now
    providers = providers if providers is not None else {}
    mk = detect_market(symbol)
    m = C.MARKETS[mk]
    out = []
    try:
        if mk not in providers:
            providers[mk] = get_provider(m)
        prov = providers[mk]
        spec = prov.resolve(symbol)
        if spec is None:
            return [dict(tf=t, png=None, log=[], err=f"{symbol} {m.provider} par nahi mila") for t in tfs]
    except Exception as e:
        return [dict(tf=t, png=None, log=[], err=f"{type(e).__name__}: {e}") for t in tfs]
    for tf in tfs:
        if tf not in TF_DAYS:
            out.append(dict(tf=tf, png=None, log=[], err=f"{tf} supported nahi (use {list(TF_DAYS)})"))
            continue
        try:
            df = drop_unclosed(prov.candles(spec, tf, TF_DAYS[tf], now), tf, now, m.session_end)
            png, mp = render_tf(symbol, df, tf, bars=TF_BARS.get(tf, 150))
            out.append(dict(tf=tf, png=png, log=mp["log"][-6:], err=None))
        except Exception as e:
            out.append(dict(tf=tf, png=None, log=[], err=f"{type(e).__name__}: {e}"))
    return out
