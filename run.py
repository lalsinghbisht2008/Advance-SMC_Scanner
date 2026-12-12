#!/usr/bin/env python3
"""SMC Scanner v2 - single entry point.

  python run.py scan --market auto               # one pass over every market that is open now
  python run.py scan --market india --dry-run    # print only, no Telegram, no state changes
  python run.py loop --market india,crypto       # run forever (local server)
  python run.py selftest                         # check tokens / data / Telegram
  python run.py test-telegram
  python run.py chart --market india --symbol BPCL --tfs 4h,1h,15m --send   # SMC structure per timeframe
  python run.py summary                          # send trade-result summary to Telegram
  python backtest.py --help
"""
from __future__ import annotations

import argparse
import logging
import sys

import pandas as pd

from smc import config as C
from smc.notifier import Telegram
from smc.runner import loop, open_markets, run_once
from smc.state import State


def _markets(arg: str, now: pd.Timestamp) -> list:
    if arg == "auto":
        return open_markets(now)
    names = [x.strip() for x in arg.split(",") if x.strip()]
    bad = [n for n in names if n not in C.MARKETS]
    if bad:
        sys.exit(f"Unknown market(s) {bad}. Choose from {list(C.MARKETS)} or 'auto'.")
    return names


def _only(args):
    if args.symbols_file:
        from smc.runner import load_symbols_file
        syms = load_symbols_file(args.symbols_file)
        if not syms:
            sys.exit(f"{args.symbols_file} is empty")
        return syms
    return [x.strip() for x in args.symbols.split(",")] if args.symbols else None


def _profiles(arg):
    if not arg:
        return None
    names = [x.strip() for x in arg.split(",")]
    bad = [n for n in names if n not in C.PROFILES]
    if bad:
        sys.exit(f"Unknown profile(s) {bad}. Choose from {list(C.PROFILES)}.")
    return names


def cmd_selftest(args) -> int:
    from smc.providers import get_provider
    from smc.utils import drop_unclosed, staleness_minutes
    now = pd.Timestamp.now(tz="UTC")
    ok = True
    tg = Telegram()
    print(f"Telegram configured : {tg.enabled}")
    if tg.enabled and args.telegram:
        print(f"Telegram test send  : {'OK' if tg.send('✅ SMC scanner v2 selftest') else 'FAILED'}")
    for name in _markets(args.market, now) if args.market != "auto" else list(C.MARKETS):
        m = C.MARKETS[name]
        prof = C.PROFILES[C.DEFAULT_PROFILES[name][0]]
        print(f"\n== {name} ({m.provider}) open_now={m.is_open(now)}")
        try:
            prov = get_provider(m)
            if m.provider == "upstox":
                from smc.providers.upstox import token_days_left
                left = token_days_left(prov.token)
                print(f"  token set: {bool(prov.token)}  days left: {None if left is None else round(left, 1)}")
            sym = args.symbol or m.symbols[0]
            spec = prov.resolve(sym)
            print(f"  symbol {sym} -> {spec}")
            if spec is None:
                ok = False
                continue
            raw = prov.fetch_frames(spec, prof, now)
            for k, tf in (("ltf", prof.ltf), ("htf", prof.htf)):
                df = raw[k]
                closed = drop_unclosed(df, tf, now, m.session_end)
                age = staleness_minutes(closed, tf, now)
                print(f"  {k} {tf}: {len(df)} candles, {len(closed)} closed, last closed "
                      f"{closed.index[-1] if len(closed) else '-'}  age={age:.0f} min")
        except Exception as e:
            ok = False
            print(f"  FAILED: {type(e).__name__}: {e}")
    return 0 if ok else 1


TF_DAYS = {"1d": 400, "4h": 90, "2h": 60, "1h": 35, "30m": 20, "15m": 10, "5m": 5, "1m": 2}


def _chart_tfs(args, prov, spec, m, now) -> int:
    """Pure structure marking per timeframe: python run.py chart --symbol X --tfs 4h,1h,15m [--send]"""
    from smc.chart import render_tf
    from smc.engine import Frame
    from smc.structure import build_map
    from smc.utils import drop_unclosed
    sym = args.symbol.upper()
    for tf in [x.strip() for x in args.tfs.split(",") if x.strip()]:
        if tf not in TF_DAYS:
            print(f"{tf}: unsupported (use {list(TF_DAYS)})")
            continue
        try:
            df = drop_unclosed(prov.candles(spec, tf, TF_DAYS[tf], now), tf, now, m.session_end)
            png, mp = render_tf(sym, df, tf)
        except Exception as e:
            print(f"{tf}: FAILED {type(e).__name__}: {e}")
            continue
        out = f"chart_{sym}_{tf}.png"
        open(out, "wb").write(png)
        print(f"{tf}: saved {out}")
        for line in mp["log"][-8:]:
            print("   ", line)
        if args.send:
            ok = Telegram().send_photo(png, f"{sym} · {tf} structure")
            print("   sent" if ok else "   Telegram send FAILED")
    return 0


def detect_market(sym: str) -> str:
    sym = sym.upper()
    if sym in C.INDEX_WATCHLIST or sym in ("FINNIFTY",):
        return "index"
    if sym.endswith("USDT") or sym.endswith("USDC"):
        return "crypto"
    if sym in C.FOREX_WATCHLIST or (len(sym) == 6 and sym.endswith(("USD", "JPY", "GBP", "EUR", "AUD", "CAD", "CHF"))):
        return "forex"
    if sym in C.MCX_WATCHLIST:
        return "mcx"
    return "india"


def cmd_map(args) -> int:
    """Shortcut: python run.py map NIFTY BPCL BTCUSDT XAUUSD   -> 4h/1h/15m structure charts (auto market)."""
    import argparse
    rc = 0
    tg = Telegram().enabled
    for sym in args.symbols:
        mk = detect_market(sym)
        print(f"\n=== {sym.upper()} ({mk}) ===")
        ns = argparse.Namespace(market=mk, symbol=sym, profile=None, tfs=args.tfs, send=tg and not args.no_send)
        try:
            rc |= cmd_chart(ns)
        except Exception as e:
            print(f"{sym}: FAILED {type(e).__name__}: {e}")
            rc = 1
    return rc


def cmd_chart(args) -> int:
    """4H structure map (+LTF) for one symbol -> PNG file, optionally to Telegram."""
    from smc.chart import render_structure_only
    from smc.providers import get_provider
    from smc.strategy import prepare
    now = pd.Timestamp.now(tz="UTC")
    name = args.market
    m = C.MARKETS[name]
    prof = C.PROFILES[args.profile or C.DEFAULT_PROFILES[name][0]]
    prov = get_provider(m)
    spec = prov.resolve(args.symbol)
    if spec is None:
        print(f"{args.symbol}: not found on {m.provider}")
        return 1
    if args.tfs:
        return _chart_tfs(args, prov, spec, m, now)
    raw = prov.fetch_frames(spec, prof, now)
    ltf, htf, _ = prepare(m, prof, raw, now)
    png, st = render_structure_only(args.symbol.upper(), htf, prof.htf, ltf, prof.ltf, htf_n=3)
    from smc.engine import Frame
    from smc.structure import build_map
    for line in build_map(Frame.from_df(htf, prof.htf, 3))["log"][-12:]:
        print("  ", line)
    out = f"chart_{args.symbol.upper()}.png"
    open(out, "wb").write(png)
    print(f"saved {out}")
    for side in ("buy", "sell"):
        d = st[side]
        print(f"  {side.upper():4s}: {d['state']}" + (f"  IDM {d['level']:.2f}" if d["level"] is not None else ""))
    if args.send:
        ok = Telegram().send_photo(png, f"{args.symbol.upper()} · {prof.htf} structure")
        print("sent" if ok else "Telegram send FAILED")
    return 0


def cmd_find_chat(args) -> int:
    """Lists the chats that messaged the bot (token is never printed)."""
    import requests
    tg = Telegram()
    if not tg.token:
        print("TELEGRAM_BOT_TOKEN .env mein nahi mila")
        return 1
    me = requests.get(f"https://api.telegram.org/bot{tg.token}/getMe", timeout=15).json()
    if not me.get("ok"):
        print("Token galat/revoked hai:", me.get("description"))
        return 1
    print(f"Bot: @{me['result']['username']}  <- Telegram mein ISI bot ko Start karke 'hi' bhejein")
    ups = requests.get(f"https://api.telegram.org/bot{tg.token}/getUpdates", timeout=15).json().get("result", [])
    seen = {}
    for u in ups:
        for k in ("message", "channel_post", "my_chat_member", "edited_message"):
            ch = (u.get(k) or {}).get("chat")
            if ch:
                seen[ch["id"]] = (ch.get("type"), ch.get("title") or ch.get("first_name") or ch.get("username"))
    if not seen:
        print("Abhi koi chat nahi mila. Bot ko message bhejein, phir ye command dobara chalayein.")
        return 1
    for cid, (typ, name) in seen.items():
        print(f"  TELEGRAM_CHAT_ID={cid}    ({typ}: {name})")
    print(f".env mein abhi: TELEGRAM_CHAT_ID={tg.chat_id!r}")
    return 0


def cmd_summary(args) -> int:
    st = State()
    today = pd.Timestamp.now(tz="Asia/Kolkata").strftime("%Y-%m-%d")
    rows = [h for h in st.history if (h.get("exit_time") or "")[:10] == today or
            pd.Timestamp(h.get("exit_time", "1970-01-01")).tz_convert("Asia/Kolkata").strftime("%Y-%m-%d") == today]
    rs = [h["r"] for h in rows if h.get("r") is not None]
    txt = (f"📊 <b>Daily summary</b> {today}\nClosed: {len(rs)} · Wins: {sum(r > 0 for r in rs)} · "
           f"Net: <b>{sum(rs):+.2f}R</b>\nStill open/pending: {len(st.active)}")
    print(txt)
    if args.send:
        Telegram().send(txt)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-v", "--verbose", action="store_true")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("scan", "loop"):
        s = sub.add_parser(name)
        s.add_argument("--market", default="auto", help="auto | india,mcx,crypto,forex")
        s.add_argument("--profile", help="5m,15m,swing (default per market)")
        s.add_argument("--dry-run", action="store_true")
        s.add_argument("--symbols", help="comma list, to scan only these")
        s.add_argument("--symbols-file", help="text file, one symbol per line (use for 1000+ stocks)")
        s.add_argument("--batch-size", type=int, default=0,
                       help="scan only the NEXT N symbols each run, then continue from there next time")
        if name == "loop":
            s.add_argument("--every", type=int, default=5, help="minutes between scans")
    t = sub.add_parser("selftest")
    t.add_argument("--market", default="auto")
    t.add_argument("--symbol")
    t.add_argument("--telegram", action="store_true", help="also send a Telegram test message")
    sub.add_parser("test-telegram")
    sub.add_parser("find-chat-id")
    bt = sub.add_parser("bot", help="Telegram listener: type NIFTY / /map BPCL 4h in the chat -> structure charts")
    bt.add_argument("--minutes", type=float, default=0, help="stop after N minutes (used by GitHub Actions)")
    mp = sub.add_parser("map", help="shortcut: structure charts (4h,1h,15m) for one or more symbols")
    mp.add_argument("symbols", nargs="+", help="NIFTY BPCL BTCUSDT XAUUSD ...")
    mp.add_argument("--tfs", default="4h,1h,15m")
    mp.add_argument("--no-send", action="store_true", help="only save PNG files, do not send to Telegram")
    ch = sub.add_parser("chart", help="draw the HTF structure map for one symbol")
    ch.add_argument("--market", default="india")
    ch.add_argument("--symbol", required=True)
    ch.add_argument("--profile")
    ch.add_argument("--tfs", help="structure only, e.g. 4h,1h,15m (one chart per timeframe)")
    ch.add_argument("--send", action="store_true", help="send the image to Telegram")
    sm = sub.add_parser("summary")
    sm.add_argument("--send", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    now = pd.Timestamp.now(tz="UTC")

    if args.cmd == "scan":
        mk = _markets(args.market, now)
        if not mk:
            logging.info("No selected market is open right now - nothing to do.")
            return 0
        only = _only(args)
        run_once(mk, _profiles(args.profile), args.dry_run, only, now, batch_size=args.batch_size)
        return 0
    if args.cmd == "loop":
        names = list(C.MARKETS) if args.market == "auto" else _markets(args.market, now)
        loop(names, _profiles(args.profile), args.dry_run, args.every, _only(args), args.batch_size)
        return 0
    if args.cmd == "selftest":
        return cmd_selftest(args)
    if args.cmd == "test-telegram":
        tg = Telegram()
        ok = tg.send("✅ <b>SMC scanner v2</b> - Telegram connection OK")
        print("sent" if ok else "FAILED (check TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID)")
        return 0 if ok else 1
    if args.cmd == "summary":
        return cmd_summary(args)
    if args.cmd == "find-chat-id":
        return cmd_find_chat(args)
    if args.cmd == "chart":
        return cmd_chart(args)
    if args.cmd == "map":
        return cmd_map(args)
    if args.cmd == "bot":
        from smc.bot import run as bot_run
        try:
            bot_run(max_minutes=args.minutes)
        except KeyboardInterrupt:
            print("bot stopped")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
