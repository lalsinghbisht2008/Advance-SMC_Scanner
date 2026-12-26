"""Telegram listener: type  NIFTY  or  /map BPCL 4h 1h  in the chat -> structure charts come back.
Only the chat set in TELEGRAM_CHAT_ID is answered; every other chat is ignored."""
from __future__ import annotations

import logging

from .mapper import charts_for, parse_message
from .notifier import Telegram, _e

log = logging.getLogger("smc.bot")

HELP = ("🤖 <b>SMC structure bot</b>\n"
        "Symbol ka naam likhiye:\n"
        "<code>NIFTY</code> · <code>BPCL</code> · <code>BTCUSDT</code> · <code>XAUUSD</code>\n"
        "Timeframe ke saath: <code>/map NIFTY 4h 1h 15m</code>\n"
        "Ek saath 4 tak symbols: <code>NIFTY BANKNIFTY</code>\n"
        "Default: 4h, 1h, 15m, 1m structure + OB/FVG marking.")


def handle(tg: Telegram, text: str, chart_fn=charts_for) -> None:
    cmd, syms, tfs = parse_message(text)
    if cmd == "help":
        tg.send(HELP)
        return
    if cmd != "map":
        return
    cache: dict = {}
    for sym in syms:
        tg.send(f"⏳ {_e(sym)} ka structure ban raha hai ({', '.join(tfs)}) ...")
        for r in chart_fn(sym, tfs, providers=cache):
            if r["png"]:
                tg.send_photo(r["png"], f"{_e(sym)} · {r['tf']} structure" +
                              ("\n" + _e(" | ".join(r["log"][-2:])) if r["log"] else ""))
            else:
                tg.send(f"⚠️ {_e(sym)} {r['tf']}: {_e(r['err'])}")


def run(chat_id: str = "", tg: Telegram | None = None, chart_fn=charts_for, max_loops: int = 0,
        max_minutes: float = 0, backlog_secs: int = 900) -> None:
    """max_minutes: stop cleanly after this long (GitHub Actions restarts it).  Messages typed while the bot was
    restarting (<= backlog_secs old) are still answered."""
    tg = tg or Telegram()
    allowed = str(chat_id or tg.chat_id)
    if not tg.enabled:
        raise SystemExit("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID .env mein set karein")
    import time
    t_end = time.time() + max_minutes * 60 if max_minutes else None
    backlog = tg.get_updates(timeout=0)                  # typed while the bot was restarting
    offset = backlog[-1]["update_id"] + 1 if backlog else None
    log.info("bot listening (chat %s). Telegram par symbol likhiye. Ctrl+C se band.", allowed)
    loops = 0
    first = True
    while True:
        batch = backlog if first else tg.get_updates(offset=offset)
        for u in batch:
            offset = u["update_id"] + 1
            msg = u.get("message") or {}
            if first and time.time() - (msg.get("date") or 0) > backlog_secs:
                continue                                 # too old: skip
            if str((msg.get("chat") or {}).get("id")) != allowed:
                log.warning("ignored message from unauthorised chat")
                continue
            try:
                handle(tg, msg.get("text") or "", chart_fn)
            except Exception as e:                      # one bad request must not stop the bot
                log.exception("handler failed")
                tg.send(f"⚠️ Error: {_e(type(e).__name__)}: {_e(str(e)[:200])}")
        first = False
        loops += 1
        if (max_loops and loops >= max_loops) or (t_end and time.time() >= t_end):
            log.info("bot stopping (time limit) - the next scheduled run takes over")
            return
