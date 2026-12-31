"""PNG charts for Telegram: HTF structure map (top) + LTF entry model (bottom). matplotlib/Agg, dark theme."""
from __future__ import annotations

import io
import os
from typing import Optional

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

from .engine import Frame  # noqa: E402
from .structure import build_map  # noqa: E402

BG, FG, GRID = "#131722", "#d1d4dc", "#232734"
UP, DN = "#26a69a", "#9598a1"
BULL, BEAR, TXT = "#2ebd85", "#f23645", "#e6c229"
IST = "Asia/Kolkata"


def _candles(ax, df: pd.DataFrame):
    x = np.arange(len(df))
    o, h, l, c = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    col = np.where(c >= o, UP, DN)
    ax.vlines(x, l, h, colors=col, linewidth=0.8, zorder=2)
    ax.bar(x, np.maximum(abs(c - o), (h.max() - l.min()) * 0.0015), bottom=np.minimum(o, c),
           color=col, width=0.8, zorder=3)


def _style(ax, df: pd.DataFrame, title: str, extra_right: int):
    ax.set_facecolor(BG)
    ax.grid(color=GRID, linewidth=0.5)
    for sp in ax.spines.values():
        sp.set_color(GRID)
    ax.tick_params(colors=FG, labelsize=8)
    ax.yaxis.tick_right()
    n = len(df)
    ax.set_xlim(-1, n + extra_right)
    step = max(1, n // 8)
    ticks = list(range(0, n, step))
    loc = df.index.tz_convert(IST)
    ax.set_xticks(ticks)
    ax.set_xticklabels([loc[i].strftime("%d %b %H:%M") if (loc[1] - loc[0]) < pd.Timedelta(days=1)
                        else loc[i].strftime("%d %b") for i in ticks])
    lo, hi = df["low"].min(), df["high"].max()
    pad = (hi - lo) * 0.06
    ax.set_ylim(lo - pad, hi + pad)
    ax.set_title(title, color=FG, fontsize=10, loc="left")


def _xpos(df: pd.DataFrame, ts) -> Optional[int]:
    if ts is None:
        return None
    i = int(df.index.searchsorted(pd.Timestamp(ts)))
    return min(i, len(df) - 1)


ZONE = {   # kind -> (colour, label)
    "bull": ("#26a69a", "FVG"), "bear": ("#ef5350", "FVG"),
    "ifvg_bull": ("#b388ff", "IFVG"), "ifvg_bear": ("#b388ff", "IFVG"),
}
OBC = {"bull": ("#4f8cff", "OB"), "bear": ("#ff9800", "OB"), "brk_bear": ("#ff9800", "BRK"), "brk_bull": ("#4f8cff", "BRK")}
LINE = {"BOS": (BULL, "-"), "CHoCH": (BEAR, "-"), "MSS": ("#e6c229", "-"), "IDM": ("#ff9800", (0, (4, 3)))}


def _zones(ax, f, off: int, nbars: int, right: int, fvg: bool = False):
    from .marks import fvg_zones, order_blocks, visible
    n = len(f)
    for z in (visible(fvg_zones(f), n, off, keep_recent=0, per_kind=2) if fvg else []):
        col, lab = ZONE[z["kind"]]
        x0 = max(z["start"] - off, 0)
        x1 = (z["end"] - off) if z["end"] is not None else nbars + right
        if x1 < 0:
            continue
        ax.add_patch(Rectangle((x0, z["lo"]), max(x1 - x0, 1), z["hi"] - z["lo"], color=col,
                               alpha=0.13 if z["touched"] else 0.22, zorder=1, lw=0))
        ax.text(x0, z["hi"], lab, color=col, fontsize=6.5, va="bottom", zorder=5)
    last = float(f.c[-1])
    allz = order_blocks(f)
    if fvg:                                         # SMC_ZONES=all: every OB / breaker (busy, for debugging)
        show = visible(allz, n, off, keep_recent=0, per_kind=1)
    else:                                           # default: ONE unmitigated OB below price (buy) + ONE above (sell)
        below = [z for z in allz if z["kind"] == "bull" and z["end"] is None and z["hi"] <= last]
        above = [z for z in allz if z["kind"] == "bear" and z["end"] is None and z["lo"] >= last]
        show = ([max(below, key=lambda z: z["hi"])] if below else []) + ([min(above, key=lambda z: z["lo"])] if above else [])
    for z in show:
        col, lab = OBC[z["kind"]]
        x0 = max(z["start"] - off, 0)
        x1 = (z["end"] - off) if z["end"] is not None else nbars + right
        if x1 < 0:
            continue
        ax.add_patch(Rectangle((x0, z["lo"]), max(x1 - x0, 1), z["hi"] - z["lo"], facecolor=col, edgecolor=col,
                               alpha=0.30, zorder=1, lw=0.8, hatch="//" if lab == "BRK" else None))
        ax.text(x0 + 0.3, z["hi"], f"{lab} {z['lo']:,.0f}-{z['hi']:,.0f}", color=col, fontsize=7.5, fontweight="bold",
                va="bottom", zorder=5)


def _sweeps(ax, f, off: int):
    from .marks import sweeps
    for sw in sweeps(f)[-4:]:
        if sw["t"] < off:
            continue
        x, y = sw["ext"] - off, (f.h[sw["ext"]] if sw["side"] == "high" else f.l[sw["ext"]])
        ax.hlines(sw["level"], max(sw["i"] - off, 0), sw["t"] - off, colors=TXT, linewidth=0.7, linestyles=":", zorder=3)
        ax.annotate("sweep", (x, y), xytext=(0, 8 if sw["side"] == "high" else -8), textcoords="offset points",
                    ha="center", va="bottom" if sw["side"] == "high" else "top", color=TXT, fontsize=7, zorder=6)


def draw_structure(ax, htf_df: pd.DataFrame, htf_tf: str, symbol: str, bars: int = 120, htf_n: int = 3, marks: bool = True):
    f = Frame.from_df(htf_df, htf_tf, htf_n)
    m = build_map(f)
    off = max(0, len(htf_df) - bars)
    d = htf_df.iloc[off:]
    _candles(ax, d)
    _style(ax, d, f"{symbol} · {htf_tf} structure", extra_right=12)
    if marks:
        _zones(ax, f, off, len(d), 10, fvg=os.environ.get("SMC_ZONES", "ob") == "all")
        _sweeps(ax, f, off)
    pts = sorted([p for p in m["pts"] if p[0] >= off], key=lambda p: p[0])
    if len(pts) > 1:                                    # zig-zag through the confirmed swings (like the reference)
        ax.plot([p[0] - off for p in pts], [p[1] for p in pts], color="#8a8f9c", linewidth=0.8, alpha=0.7, zorder=2)
    used = {}
    for x0, x1, price, label, side in m["lines"]:
        if x1 < off:
            continue
        col, ls = LINE.get(label, (BULL if side == "bull" else BEAR, "-"))
        a, b = max(x0 - off, 0), x1 - off
        ax.hlines(price, a, b, colors=col, linewidth=1.2, linestyles=ls, zorder=4)
        key = (round((a + b) / 4), round(price / max(price * 0.004, 1e-9)))
        used[key] = used.get(key, 0) + 1
        ax.text((a + b) / 2, price, f" {label} {price:,.0f} " if label in ("BOS", "CHoCH", "MSS") else f" {label} ", color="white", fontsize=7.5, ha="center",
                va="bottom" if used[key] == 1 else "top", zorder=5,
                bbox=dict(facecolor=col, edgecolor="none", pad=1.0, alpha=0.85))
    for x0, xe, price, label, side in m["rays"]:          # LL/HH/LH/HL levels extended until broken
        if (xe if xe is not None else len(htf_df)) < off:
            continue
        col = BULL if side == "bull" else BEAR
        a = max(x0 - off, 0)
        b = (xe - off) if xe is not None else len(d) + 6
        ax.hlines(price, a, b, colors=col, linewidth=0.8, linestyles=(0, (4, 3)), alpha=0.6, zorder=3)
    ch = m.get("choch")
    if ch:
        price, x0, tr = ch
        lo, hi = ax.get_ylim()
        rng = hi - lo
        far = price < lo - rng * 0.35 or price > hi + rng * 0.35
        if not far:                                   # keep the live CHoCH level inside the picture
            if price < lo:
                ax.set_ylim(price - rng * 0.05, hi)
            elif price > hi:
                ax.set_ylim(lo, price + rng * 0.05)
            a = max(x0 - off, 0)
            ax.hlines(price, a, len(d) + 11, colors=BEAR, linewidth=1.4, linestyles=(0, (6, 3)), zorder=4)
            ax.text(len(d) + 11, price, f" CHoCH {price:,.0f}\n ({'close below' if tr > 0 else 'close above'}) ",
                    color="white", fontsize=7.5, va="center", ha="right", zorder=7, clip_on=True,
                    bbox=dict(facecolor=BEAR, edgecolor="none", pad=1.5, alpha=0.9))
    seen = {}
    for idx, price, label, side in pts:
        up = label in ("HH", "LH")
        k = (idx // 3, up)
        seen[k] = seen.get(k, 0) + 1
        ax.annotate(label, (idx - off, price), xytext=(0, (9 if up else -9) + (seen[k] - 1) * (12 if up else -12)),
                    textcoords="offset points", ha="center", va="bottom" if up else "top",
                    color=TXT, fontsize=9, fontweight="bold", zorder=6)
    return m


def draw_entry(ax, ltf_df: pd.DataFrame, t: dict, bars: int = 130):
    off = max(0, len(ltf_df) - bars)
    d = ltf_df.iloc[off:]
    _candles(ax, d)
    _style(ax, d, f"{t['symbol']} · {t['ltf']} entry model  ({t['side']})", extra_right=18)
    n = len(d)
    buy = t["side"] == "BUY"
    zc = BULL if buy else BEAR

    def hline(price, col, label, ls="-"):
        if price is None:
            return
        ax.hlines(price, 0, n + 17, colors=col, linewidth=1.0, linestyles=ls, zorder=4)
        ax.text(n + 17, price, f"{label} {price:.2f}", color=col, fontsize=7.5, ha="right", va="bottom", zorder=5)

    zx = _xpos(d, t.get("sweep_time")) or 0
    for key, col in (("ob", "#4f8cff"), ("fvg", "#c77dff")):
        if t.get(key):
            lo, hi = t[key]
            ax.add_patch(Rectangle((zx, lo), n + 17 - zx, hi - lo, color=col, alpha=0.25, zorder=1))
            ax.text(zx, hi, key.upper(), color=col, fontsize=8, va="bottom", zorder=5)
    hline(t.get("pool_level"), TXT, "sweep lvl", ":")
    hline(t.get("mss_level"), FG, "MSS", ":")
    if t.get("idm_level") is not None:
        hline(t["idm_level"], "#ff9800", "IDM", "--")
    hline(t["entry"], "#4f8cff", "ENTRY")
    hline(t["sl"], BEAR, "SL")
    hline(t["tp1"], BULL, "TP1")
    hline(t["tp2"], BULL, "TP2", "--")
    for key, lab in (("sweep_time", "sweep"), ("mss_time", "MSS")):
        x = _xpos(d, t.get(key))
        if x is not None and t.get(key) is not None and pd.Timestamp(t[key]) >= d.index[0]:
            y = d["low"].iloc[x] if buy == (key == "sweep_time") else d["high"].iloc[x]
            ax.annotate(lab, (x, y), xytext=(0, -14 if y == d["low"].iloc[x] else 14), textcoords="offset points",
                        ha="center", color=zc, fontsize=8, arrowprops=dict(arrowstyle="-", color=zc))


def render(trade: dict, ltf_df: pd.DataFrame, htf_df: pd.DataFrame, htf_n: int = 3) -> bytes:
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(12, 10), gridspec_kw=dict(height_ratios=[1.1, 1]))
    fig.patch.set_facecolor(BG)
    draw_structure(a1, htf_df, trade["htf"], trade["symbol"], htf_n=htf_n)
    side = "SELL" if trade["side"] == "SELL" else "BUY"
    if trade.get("htf_idm_level") is not None:
        a1.axhline(trade["htf_idm_level"], color="#ff9800", linestyle="--", linewidth=0.9, zorder=4)
        a1.text(0.01, 0.02, f"{trade['htf']} IDM swept @ {trade['htf_idm_level']:.2f}  ->  {side} model active",
                transform=a1.transAxes, color="#ff9800", fontsize=9, va="bottom")
    draw_entry(a2, ltf_df, trade)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, facecolor=BG)
    plt.close(fig)
    return buf.getvalue()


def render_structure_only(symbol: str, htf_df: pd.DataFrame, htf_tf: str, ltf_df: Optional[pd.DataFrame] = None,
                          ltf_tf: str = "", htf_n: int = 3) -> tuple:
    """Chart for `run.py chart`: 4H structure map (+ plain LTF). Returns (png_bytes, state)."""
    two = ltf_df is not None and len(ltf_df) > 0
    fig, axes = plt.subplots(2 if two else 1, 1, figsize=(12, 10 if two else 6))
    axes = np.atleast_1d(axes)
    fig.patch.set_facecolor(BG)
    m = draw_structure(axes[0], htf_df, htf_tf, symbol, htf_n=htf_n)
    st = m["state"]
    prof_tf = htf_tf
    txt = []
    for side, d in (("BUY", st["buy"]), ("SELL", st["sell"])):
        if d["state"] == "SWEPT":
            txt.append(f"{side}: {prof_tf} IDM swept @ {d['level']:.2f} -> {ltf_tf or 'LTF'} model ON")
        elif d["state"] == "WAIT":
            txt.append(f"{side}: IDM {d['level']:.2f} not swept yet (waiting)")
    axes[0].text(0.01, 0.02, "\n".join(txt) or "no fresh 4H IDM sweep (15m model OFF)", transform=axes[0].transAxes,
                 color="#ff9800", fontsize=9, va="bottom")
    if two:
        d = ltf_df.iloc[-130:]
        _candles(axes[1], d)
        _style(axes[1], d, f"{symbol} · {ltf_tf}", extra_right=4)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, facecolor=BG)
    plt.close(fig)
    return buf.getvalue(), st


def render_tf(symbol: str, df: pd.DataFrame, tf: str, htf_n: int = 3, bars: int = 120) -> tuple:
    """One timeframe, SMC structure marking only. Returns (png_bytes, map)."""
    fig, ax = plt.subplots(1, 1, figsize=(14, 8))
    fig.patch.set_facecolor(BG)
    m = draw_structure(ax, df, tf, symbol, bars=bars, htf_n=htf_n)
    txt = [{1: "Trend: UPTREND (HH/HL)", -1: "Trend: DOWNTREND (LL/LH)", 0: "Trend: no BOS yet (range)"}[m["trend"]]]
    for side, d in (("BUY", m["state"]["buy"]), ("SELL", m["state"]["sell"])):
        if d["state"] == "SWEPT":
            txt.append(f"{side}: IDM swept @ {d['level']:.2f}")
        elif d["state"] == "WAIT":
            txt.append(f"{side}: IDM {d['level']:.2f} not swept yet")
    if m.get("choch"):
        cp, _, ctr = m["choch"]
        txt.append(f"CHoCH level: {cp:,.0f} ({'close below' if ctr > 0 else 'close above'})")
    ax.text(0.01, 0.02, "\n".join(txt), transform=ax.transAxes, color="#ff9800", fontsize=9, va="bottom")
    ax.text(0.99, 0.02, "BOS green · CHoCH red · MSS yellow · IDM dashed · OB = nearest unmitigated order block (blue = buy zone below, orange = sell zone above)",
            transform=ax.transAxes, color=FG, fontsize=7, va="bottom", ha="right", alpha=0.8)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=115, facecolor=BG)
    plt.close(fig)
    return buf.getvalue(), m
