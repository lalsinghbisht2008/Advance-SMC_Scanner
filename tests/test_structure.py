import numpy as np
import pandas as pd

from smc.engine import Frame, Params, htf_idm_state, find_setups, Info
from smc.structure import build_map, state_for
from tests import synth


def _df(h, l, c):
    n = len(c)
    idx = pd.date_range("2026-01-01", periods=n, freq="4h", tz="UTC")
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=1.0), index=idx)


def _leg():
    # prefix low (origin) -> up leg with a minor pull-back (IDM) -> high -> retrace sweeps IDM
    c = [10, 8, 9, 11, 12, 11.2, 10.4, 11.5, 13, 12, 11, 9.5, 9.8, 10.5]
    h = [x + .2 for x in c]
    l = [x - .2 for x in c]
    return np.array(h), np.array(l), np.array(c)


def test_state_wait_then_swept():
    h, l, c = _leg()
    full = Frame.from_df(_df(h, l, c), "4h", 1)
    assert htf_idm_state(full)["state"] == "SWEPT"
    early = Frame.from_df(_df(h[:10], l[:10], c[:10]), "4h", 1)
    assert htf_idm_state(early)["state"] in ("WAIT", "NONE")


def test_map_labels_both_sides_real_prices():
    h, l, c = _leg()
    m = build_map(Frame.from_df(_df(h, l, c), "4h", 1), zz=0.0)
    assert any(x[3] == "IDM" for x in m["lines"])
    assert all(p[1] > 0 for p in m["pts"])
    assert set(state_for(Frame.from_df(_df(h, l, c), "4h", 1))) == {"buy", "sell"}


def test_gate_blocks_ltf_model_until_htf_idm_swept():
    ltf, htf = synth.build("trigger")
    on = find_setups(ltf, htf, None, "5m", "1h", Params(min_score=0, require_htf_idm=False), Info())
    gated = find_setups(ltf, htf, None, "5m", "1h", Params(min_score=0, require_htf_idm=True), Info())
    assert len(gated) <= len(on)
    for s in gated:
        assert s.htf_idm_level is not None and s.htf_idm_time is not None


def test_stale_htf_sweep_expires():
    h, l, c = _leg()
    f = Frame.from_df(_df(h, l, c), "4h", 1)
    assert htf_idm_state(f)["state"] == "SWEPT"
    assert htf_idm_state(f, max_age=0)["state"] != "SWEPT" or htf_idm_state(f)["taken_idx"] == len(f) - 1
    assert htf_idm_state(f, max_age=-1)["state"] != "SWEPT"


def test_zigzag_idm_ignores_small_wiggle():
    from smc.engine import _pivots, walk_up
    # up leg 10->20 with a big pull-back (IDM=14) and a tiny wiggle (IDM-like 18.6) right before the high
    c = [10, 8, 9, 12, 14.5, 13, 14, 16, 17.5, 18.6, 18.2, 19, 20, 19, 17, 13.2, 14, 21]
    h = np.array(c) + .2
    l = np.array(c) - .2
    cc = np.array(c)
    ph, pl = _pivots(h, l, 1)
    f = Frame.from_df(_df(h, l, cc), "4h", 1)
    plain = walk_up(h, l, cc, ph, pl, 1)
    strict = walk_up(h, l, cc, ph, pl, 1, atr=f.atr, zz=1.0)
    p_idm, s_idm = plain["events"], strict["events"]
    assert any(e["kind"] == "IDM_TAKEN" for e in p_idm)
    # strict mode must never pick a level that is a smaller wiggle than the plain one
    if any(e["kind"] == "IDM_TAKEN" for e in s_idm):
        sl = next(e for e in s_idm if e["kind"] == "IDM_TAKEN")["level"]
        pl_ = next(e for e in p_idm if e["kind"] == "IDM_TAKEN")["level"]
        assert sl <= pl_


def test_trend_segments_alternate_and_marks_run():
    import numpy as np, pandas as pd
    from smc.marks import fvg_zones, order_blocks, sweeps
    rng = np.random.default_rng(3)
    n = 600
    c = np.cumsum(rng.normal(0, 1, n)) + 100
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + abs(rng.normal(0, .4, n)); l = np.minimum(o, c) - abs(rng.normal(0, .4, n))
    df = pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=1.0),
                      index=pd.date_range("2026-01-01", periods=n, freq="1h", tz="UTC"))
    f = Frame.from_df(df, "1h", 3)
    m = build_map(f, zz=0.0)
    assert m["trend"] in (-1, 0, 1)
    labs = [x[3] for x in m["lines"]]
    assert "BOS" in labs and set(labs) <= {"IDM", "BOS", "CHoCH"}
    assert fvg_zones(f) and order_blocks(f) and sweeps(f)


def test_idm_is_pullback_low_that_broke_prior_high_candle_low():
    import numpy as np, pandas as pd
    from smc.engine import walk_up
    # up-leg to 110, pullback breaks that candle's low to 103 (=IDM), up to 120, then sweep 103 -> BOS
    path = [100, 102, 105, 108, 110, 107, 104, 103, 106, 109, 113, 117, 120, 116, 112, 108, 104, 102, 107, 112, 118, 124]
    c = np.array(path, float)
    h = c + 1; l = c - 1; o = np.r_[c[0], c[:-1]]
    df = pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=1.0),
                      index=pd.date_range("2026-01-01", periods=len(c), freq="1h", tz="UTC"))
    f = Frame.from_df(df, "1h", 1)
    ev = walk_up(f.h, f.l, f.c, f.ph, f.pl, f.n)["events"]
    taken = [e for e in ev if e["kind"] == "IDM_TAKEN"]
    assert taken and abs(taken[0]["level"] - 102.0) < 1e-9 and taken[0]["high"] == 121.0


def test_hl_is_not_the_idm_sweep_low():
    import numpy as np, pandas as pd
    from smc.engine import walk_up
    path = [100, 102, 105, 108, 110, 107, 104, 103, 106, 109, 113, 117, 120, 116, 112, 108, 104, 102,
            100, 105, 108, 106, 110, 114, 118, 124, 126]
    c = np.array(path, float)
    h = c + 1; l = c - 1; o = np.r_[c[0], c[:-1]]
    df = pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=1.0),
                      index=pd.date_range("2026-01-01", periods=len(c), freq="1h", tz="UTC"))
    f = Frame.from_df(df, "1h", 1)
    ev = walk_up(f.h, f.l, f.c, f.ph, f.pl, f.n)["events"]
    bos = [e for e in ev if e["kind"] == "BOS_UP"]
    sweep_low = 99.0   # bar of close 100 = IDM-sweep extreme
    assert bos and bos[0]["hl"] > sweep_low


def test_lower_high_after_peak_is_never_a_hh():
    import numpy as np, pandas as pd
    from smc.engine import walk_up
    # BOS leg peaks at 130 (no IDM inside that leg), then a LOWER high 118 forms: must not become the HH candidate
    path = [100, 102, 105, 108, 110, 107, 104, 103, 106, 109, 113, 117, 120, 116, 112, 108, 104, 102, 107, 112,
            118, 124, 130, 126, 122, 119, 123, 118, 114, 111]
    c = np.array(path, float); h = c + 1; l = c - 1; o = np.r_[c[0], c[:-1]]
    df = pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=1.0),
                      index=pd.date_range("2026-01-01", periods=len(c), freq="1h", tz="UTC"))
    f = Frame.from_df(df, "1h", 1)
    wk = walk_up(f.h, f.l, f.c, f.ph, f.pl, f.n)
    assert wk["cand"] is None or wk["cand"][0] >= 131.0


def test_wick_above_hh_after_idm_taken_needs_its_own_idm():
    import numpy as np, pandas as pd
    from smc.engine import walk_up
    base = [100, 102, 105, 108, 110, 107, 104, 103, 106, 109, 113, 117, 120, 116, 112, 108, 104, 102, 107, 112,
            116, 114, 111, 108, 113, 117, 119, 115]
    c = np.array(base, float); h = c + 1; l = c - 1
    h[26] = 126.0                       # wick far above the 121 HH, closes stay below it
    o = np.r_[c[0], c[:-1]]
    df = pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=1.0),
                      index=pd.date_range("2026-01-01", periods=len(c), freq="1h", tz="UTC"))
    f = Frame.from_df(df, "1h", 1)
    wk = walk_up(f.h, f.l, f.c, f.ph, f.pl, f.n)
    assert not any(e["kind"] == "BOS_UP" for e in wk["events"])
    assert wk["cand"] is None or wk["cand"][0] >= 126.0


def test_seeded_protected_low_is_replaced_by_first_bos_leg_hl():
    import numpy as np, pandas as pd
    from smc.engine import walk_up
    path = [100, 102, 105, 108, 110, 107, 104, 103, 106, 109, 113, 117, 120, 116, 112, 108, 104, 102, 107, 112, 118, 124, 130]
    c = np.array(path, float); h = c + 1; l = c - 1; o = np.r_[c[0], c[:-1]]
    df = pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=1.0),
                      index=pd.date_range("2026-01-01", periods=len(c), freq="1h", tz="UTC"))
    f = Frame.from_df(df, "1h", 1)
    wk = walk_up(f.h, f.l, f.c, f.ph, f.pl, f.n, hl0=50.0, major_hl=True)
    bos = [e for e in wk["events"] if e["kind"] == "BOS_UP"]
    assert bos and bos[0]["hl"] > 90.0          # not the seeded 50


def test_key_levels_and_level_pools():
    import numpy as np, pandas as pd
    from smc.levels import key_levels
    from smc.engine import _level_pools
    rng = np.random.default_rng(3)
    n = 700
    c = np.cumsum(rng.normal(0, 1, n)) + 100
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + abs(rng.normal(0, .4, n)); l = np.minimum(o, c) - abs(rng.normal(0, .4, n))
    df = pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=1.0),
                      index=pd.date_range("2026-01-01", periods=n, freq="1h", tz="UTC"))
    lv = key_levels(df, "1h")
    assert lv and {x["kind"] for x in lv} <= {"IDM", "CHoCH"}
    last = float(c[-1])
    longs = _level_pools(lv, last, False)
    shorts = _level_pools(lv, last, True)
    assert all(p.level < last for p in longs) and all(-p.level > last for p in shorts)
    assert len(longs) + len(shorts) == len([x for x in lv if x["level"] != last])


def test_analyze_with_level_profile_runs():
    import numpy as np, pandas as pd
    from smc import config as C
    from smc.strategy import analyze
    rng = np.random.default_rng(5)
    def mk(n, freq, vol):
        c = np.cumsum(rng.normal(0, vol, n)) + 25000
        o = np.r_[c[0], c[:-1]]
        h = np.maximum(o, c) + abs(rng.normal(0, vol / 2, n)); l = np.minimum(o, c) - abs(rng.normal(0, vol / 2, n))
        return pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=1.0),
                            index=pd.date_range("2026-01-05 03:45", periods=n, freq=freq, tz="UTC"))
    raw = {"ltf": mk(900, "1min", 3), "htf": mk(300, "15min", 12), "daily": mk(30, "1D", 80),
           "lvl_15m": mk(400, "15min", 12), "lvl_1h": mk(400, "1h", 30)}
    now = raw["ltf"].index[-1] + pd.Timedelta(minutes=1)
    setups, _, note = analyze(C.MARKETS["index"], C.PROFILES["lvl1m"], "NIFTY", raw, now)
    assert isinstance(setups, list)


def test_choch_needs_the_break_to_hold():
    import numpy as np, pandas as pd
    from smc.engine import walk_up
    def run(path, hold):
        c = np.array(path, float); h = c + 1; l = c - 1; o = np.r_[c[0], c[:-1]]
        df = pd.DataFrame(dict(open=o, high=h, low=l, close=c, volume=1.0),
                          index=pd.date_range("2026-01-01", periods=len(c), freq="1h", tz="UTC"))
        f = Frame.from_df(df, "1h", 1)
        return [e["kind"] for e in walk_up(f.h, f.l, f.c, f.ph, f.pl, f.n, hl0=100.0, choch_hold=hold)["events"]]
    wick = [105, 106, 108, 107, 109, 99, 108, 110, 112, 111, 113, 115]      # one close below, then reclaimed
    real = [105, 106, 108, 107, 109, 99, 98, 97, 96, 95, 94, 93]            # stays below
    assert "CHOCH_DOWN" in run(wick, 0) and "CHOCH_DOWN" not in run(wick, 3)
    assert "CHOCH_DOWN" in run(real, 3)


def test_level_targets_are_on_the_profit_side():
    from smc.engine import _level_targets
    import pandas as pd
    t = pd.Timestamp("2026-01-01", tz="UTC")
    lv = [dict(level=110.0, kind="CHoCH", tf="1h", known_at=t), dict(level=90.0, kind="IDM", tf="15m", known_at=t)]
    assert [p.level for p in _level_targets(lv, 100.0, False)] == [110.0]      # long: levels above
    assert [p.level for p in _level_targets(lv, 100.0, True)] == [-90.0]       # short (flipped): levels below
