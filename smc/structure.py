"""HTF/LTF structure map (HH/HL/LH/LL, IDM sweep, BOS, CHoCH) built from the same IDM walker the scanner uses.

ONE consistent trend path (like the 'structure mapping' reference):
  uptrend:  swing high -> pull-back -> IDM swept -> HH confirmed -> close above HH = BOS  (HL = sweep low)
  CHoCH:    close below the protected HL  -> trend flips to DOWN
  downtrend: the mirror image (LL / LH, IDM = a pull-back high, BOS = close below LL, CHoCH = close above LH)
Only the walker of the CURRENT trend is drawn, so bullish and bearish marks never overlap in time."""
from __future__ import annotations

from .engine import Frame, htf_idm_state, walk_up

ZZ = 2.0


def _ray_end(f: Frame, idx: int, price: float, bear_high: bool):
    """First bar after idx where the level is broken (None = still intact)."""
    for t in range(idx + 1, len(f)):
        if (bear_high and f.h[t] > price) or (not bear_high and f.l[t] < price):
            return t
    return None


def _emit(f, g, sg, ev, pos, lines, pts, rays, log, internal=False):
    side = "bear" if sg < 0 else "bull"
    hi_lbl, lo_lbl = ("LL", "LH") if sg < 0 else ("HH", "HL")
    sweep_pt = None
    for k, e in enumerate(ev):
        when = f.t[e["idx"]].strftime("%d %b %H:%M")
        if e["kind"] == "IDM_TAKEN":
            lines.append((e["idm_idx"], e["idx"], sg * e["level"], "IDM", side))
            pts.append((e["high_idx"], sg * e["high"], hi_lbl, side))
            sweep_pt = (e["idx"], sg * g.l[e["idx"]], lo_lbl, side)
            pts.append(sweep_pt)
            nxt = next((x["idx"] for x in ev[k + 1:] if x["kind"] in ("BOS_UP", "CHOCH_DOWN")), None)
            rays.append((e["high_idx"], nxt, sg * e["high"], hi_lbl, side))
            rays.append((e["idx"], _ray_end(f, e["idx"], sweep_pt[1], sg < 0), sweep_pt[1], lo_lbl, side))
            log.append(f"{side}: IDM {sg * e['level']:.2f} swept {when} -> {hi_lbl} {sg * e['high']:.2f} confirmed, "
                       f"{lo_lbl} {sweep_pt[1]:.2f}")
        elif e["kind"] == "BOS_UP":
            lines.append((e["level_idx"], e["idx"], sg * e["level"], "BOS", side))
            if sweep_pt in pts:
                pts.remove(sweep_pt)
            if e.get("hl_idx") is not None:
                pts.append((e["hl_idx"], sg * e["hl"], lo_lbl, side))
            sweep_pt = None
            log.append(f"{side}: BOS {when} (close beyond {sg * e['level']:.2f})")
        elif e["kind"] == "CHOCH_DOWN":
            x0 = e.get("level_idx")
            nm = "MSS" if internal else "CHoCH"
            lines.append((pos if x0 is None else x0, e["idx"], sg * e["level"], nm, side))
            log.append(f"{side}: {nm} {when} (close beyond {sg * e['level']:.2f})" + ("" if internal else " -> trend flips"))


def build_map(f: Frame, max_age: int = 24, zz: float = ZZ) -> dict:
    """{'lines': [(x0, x1, price, label, side)], 'pts': [(idx, price, label, side)],
        'rays': [(x0, x_end|None, price, label, side)], 'log': [str], 'trend': +1|-1|0, 'state': {...}} (real prices)."""
    N = len(f)
    frames = {1: (f, 1.0), -1: (f.flip(), -1.0)}
    lines, pts, rays, log = [], [], [], []

    def run(tr, start, hl0):
        g = frames[tr][0]
        return walk_up(g.h, g.l, g.c, g.ph, g.pl, g.n, start=start, hl0=hl0, atr=g.atr, zz=zz, major_hl=True, choch_hold=3)

    trend, pos, hl0, guard = None, 0, None, 0
    choch = None
    while pos < N - 1 and guard < 60:
        guard += 1
        if trend is None:
            wks = {tr: run(tr, pos, None) for tr in frames}
            runs = {tr: w["events"] for tr, w in wks.items()}
            first = {tr: next((e["idx"] for e in ev if e["kind"] == "BOS_UP"), None) for tr, ev in runs.items()}
            valid = {tr: i for tr, i in first.items() if i is not None}
            if not valid:                           # no BOS yet: show the leg whose IDM sweep is the latest
                best = max(runs, key=lambda tr: max([e["idx"] for e in runs[tr] if e["kind"] == "IDM_TAKEN"], default=-1))
                g, sg = frames[best]
                _emit(f, g, sg, [e for e in runs[best] if e["kind"] == "IDM_TAKEN"][-1:], pos, lines, pts, rays, log)
                break
            trend = min(valid, key=valid.get)
            wk = wks[trend]
        else:
            wk = run(trend, pos, hl0)
        evs = wk["events"]
        g, sg = frames[trend]
        cut = next((i for i, e in enumerate(evs) if e["kind"] == "CHOCH_DOWN"), None)
        _emit(f, g, sg, evs if cut is None else evs[:cut + 1], pos, lines, pts, rays, log)
        if cut is None:
            if wk.get("hl") is not None:               # live protected level: where the next CHoCH would happen
                choch = (sg * wk["hl"], wk.get("hl_idx") if wk.get("hl_idx") is not None else pos, trend)
            break
        ch = evs[cut]
        x0 = ch.get("level_idx")
        x0 = pos if x0 is None else x0
        hh = float(g.h[max(x0, 0):ch["idx"] + 1].max())      # highest point of the broken trend = protected level
        trend, pos, hl0 = -trend, ch["idx"], -hh
    # internal (counter-trend) structure from the latest extreme of the main trend: the pullback's own
    # IDM / BOS / MSS - this is what the lower-timeframe entry model trades.
    if trend and N > 30:
        want = "HH" if trend > 0 else "LL"
        ext = [p[0] for p in pts if p[2] == want]
        if ext:
            gc, sgc = frames[-trend]
            w2 = walk_up(gc.h, gc.l, gc.c, gc.ph, gc.pl, gc.n, start=max(ext), atr=gc.atr, zz=zz)["events"]
            cut2 = next((i for i, e in enumerate(w2) if e["kind"] == "CHOCH_DOWN"), None)
            if w2:
                log.append("internal (counter-trend) structure:")
                _emit(f, gc, sgc, w2 if cut2 is None else w2[:cut2 + 1], max(ext), lines, pts, rays, log, internal=True)
    seen_l, seen_p = set(), set()
    lines = [x for x in lines if not ((x[3], round(x[2], 2), x[1]) in seen_l or seen_l.add((x[3], round(x[2], 2), x[1])))]
    pts = [x for x in pts if not ((x[0], x[2]) in seen_p or seen_p.add((x[0], x[2])))]
    if choch:
        log.append(f"live CHoCH level: {choch[0]:.2f} ({'close below' if choch[2] > 0 else 'close above'})")
    return {"lines": lines, "pts": pts, "rays": rays, "log": log, "trend": trend or 0, "choch": choch,
            "state": state_for(f, max_age, zz)}


def state_for(f: Frame, max_age: int = 24, zz: float = ZZ) -> dict:
    """IDM state for BOTH directions in real prices.
    buy  = bullish leg (IDM = low below price);  sell = bearish leg (IDM = high above price)."""
    b = htf_idm_state(f, max_age, zz)
    s = htf_idm_state(f.flip(), max_age, zz)
    for d, sg in ((b, 1.0), (s, -1.0)):
        for k in ("level", "high"):
            if d[k] is not None:
                d[k] = sg * d[k]
    return {"buy": b, "sell": s}
