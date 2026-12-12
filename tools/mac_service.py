#!/usr/bin/env python3
"""Run the Telegram structure bot automatically on a Mac (starts at login, restarts if it crashes).

  python tools/mac_service.py install     # one time
  python tools/mac_service.py status
  python tools/mac_service.py logs        # last log lines
  python tools/mac_service.py uninstall
  python tools/mac_service.py print       # show the generated launchd file only
"""
from __future__ import annotations

import os
import plistlib
import subprocess
import sys
from pathlib import Path

LABEL = "com.smc.structurebot"
ROOT = Path(__file__).resolve().parent.parent
PLIST = Path.home() / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LOG = Path.home() / "Library" / "Logs" / "smc_bot.log"


def build_plist() -> dict:
    py = ROOT / ".venv" / "bin" / "python"
    py = py if py.exists() else Path(sys.executable)
    return {
        "Label": LABEL,
        # caffeinate -i: the Mac does not idle-sleep while the bot is running
        "ProgramArguments": ["/usr/bin/caffeinate", "-i", str(py), str(ROOT / "run.py"), "bot"],
        "WorkingDirectory": str(ROOT),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 30,
        "StandardOutPath": str(LOG),
        "StandardErrorPath": str(LOG),
        "EnvironmentVariables": {"PYTHONUNBUFFERED": "1"},
    }


def sh(*cmd) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True)


def main() -> int:
    act = sys.argv[1] if len(sys.argv) > 1 else "install"
    uid = os.getuid() if hasattr(os, "getuid") else 0
    dom = f"gui/{uid}"
    if act == "print":
        print(plistlib.dumps(build_plist()).decode())
        return 0
    if act == "install":
        if not (ROOT / ".env").exists():
            print(".env nahi mili - pehle TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID wali .env banaiye")
            return 1
        PLIST.parent.mkdir(parents=True, exist_ok=True)
        LOG.parent.mkdir(parents=True, exist_ok=True)
        sh("launchctl", "bootout", f"{dom}/{LABEL}")                  # replace an older copy, ignore errors
        PLIST.write_bytes(plistlib.dumps(build_plist()))
        r = sh("launchctl", "bootstrap", dom, str(PLIST))
        if r.returncode != 0:
            print("launchctl error:", r.stderr.strip() or r.stdout.strip())
            return 1
        sh("launchctl", "kickstart", "-k", f"{dom}/{LABEL}")
        print("Bot service install ho gayi. Ab Mac login hote hi bot apne aap chalega.")
        print(f"Logs: {LOG}   (dekhne ke liye: python tools/mac_service.py logs)")
        return 0
    if act == "uninstall":
        sh("launchctl", "bootout", f"{dom}/{LABEL}")
        PLIST.unlink(missing_ok=True)
        print("Bot service hata di.")
        return 0
    if act == "status":
        r = sh("launchctl", "print", f"{dom}/{LABEL}")
        print("RUNNING" if r.returncode == 0 and "state = running" in r.stdout else "NOT RUNNING")
        return 0
    if act == "logs":
        print("\n".join(LOG.read_text().splitlines()[-25:]) if LOG.exists() else "abhi koi log nahi")
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
