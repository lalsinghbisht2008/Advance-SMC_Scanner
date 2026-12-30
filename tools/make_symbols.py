"""Build symbols.txt (one NSE symbol per line) for the 1000-stock scan.

  python tools/make_symbols.py                 # Nifty 500 + Microcap 250 (~750 liquid names), NSE index files
  python tools/make_symbols.py --source all    # EVERY NSE equity (EQ series) from the Upstox master (~2000+)
  python tools/make_symbols.py --source all --limit 1000

Only symbols that exist in the Upstox instrument master are kept, so the scanner can resolve every one.
"""
from __future__ import annotations

import argparse
import csv
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

NSE_FILES = ["ind_nifty500list.csv", "ind_niftymicrocap250_list.csv", "ind_niftymicrocap250list.csv"]
HOSTS = ["https://archives.nseindia.com/content/indices/", "https://www.niftyindices.com/IndexConstituent/"]
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/120 Safari/537.36"}


def parse_symbols(text: str) -> list:
    """Symbol column of an NSE index constituents CSV."""
    rows = list(csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))
    out = []
    for r in rows:
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        if r.get("symbol"):
            out.append(r["symbol"].upper())
    return out


def fetch_nse() -> list:
    import requests
    got, seen = [], set()
    for name in NSE_FILES:
        for host in HOSTS:
            try:
                resp = requests.get(host + name, headers=UA, timeout=30)
                if resp.status_code == 200 and "symbol" in resp.text[:300].lower():
                    syms = parse_symbols(resp.text)
                    print(f"  {name}: {len(syms)} symbols")
                    for s in syms:
                        if s not in seen:
                            seen.add(s)
                            got.append(s)
                    break
            except Exception as e:                      # try the next host / file
                print(f"  {name} @ {host}: {type(e).__name__}")
    return got


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["nse", "all"], default="nse")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--out", default="symbols.txt")
    a = ap.parse_args()

    from smc.providers.instruments import InstrumentResolver
    master = set(InstrumentResolver()._load("NSE")["eq"])      # tradable NSE equity symbols known to Upstox
    print(f"Upstox NSE equity symbols: {len(master)}")
    if a.source == "nse":
        syms = [s for s in fetch_nse() if s in master]
        if len(syms) < 300:
            print("NSE index files could not be fetched -> falling back to every Upstox NSE equity")
            syms = sorted(master)
    else:
        syms = sorted(master)
    if a.limit:
        syms = syms[: a.limit]
    Path(a.out).write_text("\n".join(syms) + "\n", encoding="utf-8")
    print(f"wrote {len(syms)} symbols -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
