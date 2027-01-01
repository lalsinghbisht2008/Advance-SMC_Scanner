from smc.bot import handle, run
from smc.mapper import detect_market, parse_message


def test_parse_message():
    assert parse_message("NIFTY") == ("map", ["NIFTY"], ["1d", "4h", "1h", "15m", "1m"])
    assert parse_message("/map bpcl 4h 1h") == ("map", ["BPCL"], ["4h", "1h"])
    assert parse_message("btcusdt, xauusd 15m")[1] == ["BTCUSDT", "XAUUSD"]
    assert parse_message("/start")[0] == "help" and parse_message("help")[0] == "help"
    assert parse_message("")[0] == "none" and parse_message("/unknown x")[0] == "none"
    assert len(parse_message("A1 B2 C3 D4 E5 F6")[1]) == 4           # capped


def test_detect_market():
    assert [detect_market(x) for x in ("NIFTY", "SOLUSDT", "XAUUSD", "GOLD", "BPCL")] == \
        ["index", "crypto", "forex", "mcx", "india"]


class FakeTg:
    enabled = True
    chat_id = "111"

    def __init__(self, batches):
        self.batches, self.texts, self.photos = list(batches), [], []

    def get_updates(self, offset=None, timeout=25):
        return self.batches.pop(0) if self.batches else []

    def send(self, t):
        self.texts.append(t)
        return True

    def send_photo(self, png, caption=""):
        self.photos.append(caption)
        return True


def fake_charts(sym, tfs, providers=None):
    return [dict(tf=t, png=b"x" if t != "1m" else None, log=["bull: BOS"], err=None if t != "1m" else "boom") for t in tfs]


def test_handle_sends_photos_and_errors():
    tg = FakeTg([])
    handle(tg, "NIFTY 4h 1m", fake_charts)
    assert len(tg.photos) == 1 and "4h" in tg.photos[0]
    assert any("boom" in t for t in tg.texts)


def test_only_authorised_chat_is_answered():
    ok = {"update_id": 5, "message": {"chat": {"id": 111}, "text": "BPCL"}}
    bad = {"update_id": 6, "message": {"chat": {"id": 999}, "text": "BPCL"}}
    tg = FakeTg([[], [bad, ok]])                      # first call = (empty) backlog
    run(tg=tg, chart_fn=fake_charts, max_loops=2)
    assert len(tg.photos) == 4                         # only the authorised message produced charts


def test_backlog_recent_answered_old_skipped():
    import time
    new = {"update_id": 1, "message": {"chat": {"id": 111}, "text": "BPCL", "date": int(time.time()) - 60}}
    old = {"update_id": 2, "message": {"chat": {"id": 111}, "text": "TCS", "date": int(time.time()) - 5000}}
    tg = FakeTg([[old, new]])
    run(tg=tg, chart_fn=fake_charts, max_loops=1)
    assert len(tg.photos) == 4 and any("BPCL" in t for t in tg.texts)


def test_time_limit_stops_loop():
    tg = FakeTg([])
    run(tg=tg, chart_fn=fake_charts, max_minutes=0.0001)      # returns by itself
