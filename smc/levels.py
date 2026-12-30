"""Key structure levels of a timeframe, used as liquidity pools for the lower-timeframe entry model.

  * IDM    - the inducement of a leg whose HH/LL is not confirmed yet (resting liquidity, still unswept)
  * CHoCH  - the protected low (uptrend) / protected high (downtrend): the level whose close-break flips the trend

A sweep of any of these on the 15m or 1h chart is the trigger for the 1-minute MSS / IDM / OB model."""
from __future__ import annotations

from .engine import Frame
from .structure import build_map, state_for


def key_levels(df, tf: str, n: int = 3) -> list:
    if df is None or len(df) < 60:
        return []
    f = Frame.from_df(df, tf, n)
    out = []
    for side, d in state_for(f).items():
        if d["state"] == "WAIT" and d["level"] is not None and d["idm_idx"] is not None:
            k = f.t[min(d["idm_idx"] + f.n, len(f) - 1)] + f.delta
            out.append(dict(level=float(d["level"]), kind="IDM", tf=tf, known_at=k, side=side))
    ch = build_map(f).get("choch")
    if ch:
        price, idx, trend = ch
        k = f.t[min(idx + f.n, len(f) - 1)] + f.delta
        out.append(dict(level=float(price), kind="CHoCH", tf=tf, known_at=k, side="buy" if trend > 0 else "sell"))
    return out
