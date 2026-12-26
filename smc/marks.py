"""Imbalance / order-block / breaker / IFVG / liquidity-sweep marks for charts (display layer, causal).

Bullish OB  = last bearish candle BEFORE the impulse candle that leaves a bullish FVG (imbalance).
Bearish OB  = mirror.  An OB that is closed through becomes a BREAKER (opposite polarity).
FVG that is closed through becomes an IFVG (opposite polarity)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from .engine import Frame


def _avgbody(f: Frame) -> np.ndarray:
    return pd.Series(np.abs(f.c - f.o)).rolling(20, min_periods=5).mean().shift(1).to_numpy()


def fvg_zones(f: Frame, min_atr: float = 0.1) -> list:
    """[{kind bull|bear|ifvg_bull|ifvg_bear, k, lo, hi, start, end, touched}]"""
    out = []
    for k in range(2, len(f)):
        if f.l[k] > f.h[k - 2] and f.l[k] - f.h[k - 2] >= min_atr * f.atr[k]:
            out.append(dict(kind="bull", k=k, lo=f.h[k - 2], hi=f.l[k], start=k - 1))
        elif f.h[k] < f.l[k - 2] and f.l[k - 2] - f.h[k] >= min_atr * f.atr[k]:
            out.append(dict(kind="bear", k=k, lo=f.h[k], hi=f.l[k - 2], start=k - 1))
    res = []
    for z in out:
        z["end"], z["touched"] = None, None
        for t in range(z["k"] + 1, len(f)):
            if z["touched"] is None and ((z["kind"] == "bull" and f.l[t] <= z["hi"]) or
                                         (z["kind"] == "bear" and f.h[t] >= z["lo"])):
                z["touched"] = t
            if (z["kind"] == "bull" and f.c[t] < z["lo"]) or (z["kind"] == "bear" and f.c[t] > z["hi"]):
                z["end"] = t                       # closed through -> inverted FVG from here
                res.append(dict(kind="ifvg_bear" if z["kind"] == "bull" else "ifvg_bull", k=t, lo=z["lo"], hi=z["hi"],
                                start=t, end=None, touched=None))
                break
        res.append(z)
    return res


def order_blocks(f: Frame, disp_mult: float = 1.2, search: int = 6) -> list:
    """[{kind bull|bear|brk_bear|brk_bull, i, lo, hi, start, end, touched}]"""
    ab = _avgbody(f)
    body = np.abs(f.c - f.o)
    obs, seen = [], set()
    for z in fvg_zones(f):
        if z["kind"] not in ("bull", "bear"):
            continue
        j = z["k"] - 1                                  # impulse candle that leaves the imbalance
        if np.isnan(ab[j]) or body[j] < disp_mult * ab[j]:
            continue
        bull = z["kind"] == "bull"
        for i in range(j - 1, max(j - search, 0) - 1, -1):
            if (f.c[i] < f.o[i]) if bull else (f.c[i] > f.o[i]):
                if i not in seen:
                    seen.add(i)
                    obs.append(dict(kind=z["kind"], i=i, lo=f.l[i], hi=f.h[i], start=i, imb=j, fvg=(z["lo"], z["hi"])))
                break
    res = []
    for ob in obs:
        ob["end"], ob["touched"] = None, None
        for t in range(ob["imb"] + 1, len(f)):
            if ob["touched"] is None and ((ob["kind"] == "bull" and f.l[t] <= ob["hi"]) or
                                          (ob["kind"] == "bear" and f.h[t] >= ob["lo"])):
                ob["touched"] = t
            if (ob["kind"] == "bull" and f.c[t] < ob["lo"]) or (ob["kind"] == "bear" and f.c[t] > ob["hi"]):
                ob["end"] = t
                res.append(dict(kind="brk_bear" if ob["kind"] == "bull" else "brk_bull", i=t, lo=ob["lo"], hi=ob["hi"],
                                start=t, end=None, touched=None, imb=t, fvg=None))
                break
        res.append(ob)
    return res


def sweeps(f: Frame, reject: int = 3) -> list:
    """Liquidity sweeps of confirmed swing points: wick through the level, close back inside within `reject` bars."""
    out = []
    for side, piv, arr in (("high", f.ph, f.h), ("low", f.pl, f.l)):
        for i in piv:
            lvl, first = arr[i], i + f.n + 1
            for t in range(first, len(f)):
                broke = arr[t] > lvl if side == "high" else arr[t] < lvl
                if not broke:
                    continue
                back = any((f.c[k] < lvl) if side == "high" else (f.c[k] > lvl) for k in range(t, min(t + reject, len(f))))
                if back:
                    ext = t + int(np.argmax(f.h[t:t + reject]) if side == "high" else np.argmin(f.l[t:t + reject]))
                    out.append(dict(side=side, level=lvl, i=i, t=t, ext=ext))
                break
    return sorted(out, key=lambda s: s["t"])


def visible(zones: list, n: int, off: int, keep_recent: int = 25, per_kind: int = 4) -> list:
    """Declutter: active zones + recently ended ones inside the window, newest `per_kind` of each kind."""
    sel = [z for z in zones if z["start"] >= off - 5 and (z["end"] is None or z["end"] >= n - keep_recent)]
    out = []
    for kind in {z["kind"] for z in sel}:
        ks = sorted([z for z in sel if z["kind"] == kind], key=lambda z: z["start"])
        out += ks[-per_kind:]
    return out
