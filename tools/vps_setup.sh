#!/usr/bin/env bash
# Run ON the server (Ubuntu/Debian) inside the smc_scanner folder:  bash tools/vps_setup.sh
# Installs python deps in a venv and registers a systemd service so the Telegram bot runs 24/7 and
# restarts itself after a crash or a server reboot.
set -euo pipefail
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ -f "$DIR/.env" ] || { echo ".env nahi mili in $DIR - pehle .env copy karein"; exit 1; }
if command -v apt-get >/dev/null; then
  sudo apt-get update -y && sudo apt-get install -y python3 python3-venv python3-pip
fi
python3 -m venv "$DIR/.venv"
"$DIR/.venv/bin/python" -m pip install -q --upgrade pip
"$DIR/.venv/bin/python" -m pip install -q -r "$DIR/requirements.txt"
"$DIR/.venv/bin/python" -c "import matplotlib; print('matplotlib OK')"
USER_NAME="$(id -un)"
sudo tee /etc/systemd/system/smc-bot.service >/dev/null <<UNIT
[Unit]
Description=SMC Telegram structure bot
After=network-online.target
Wants=network-online.target

[Service]
User=${USER_NAME}
WorkingDirectory=${DIR}
ExecStart=${DIR}/.venv/bin/python ${DIR}/run.py bot
Restart=always
RestartSec=15
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
UNIT
sudo systemctl daemon-reload
sudo systemctl enable --now smc-bot
sleep 3
systemctl is-active smc-bot && echo "Bot chal raha hai. Logs: journalctl -u smc-bot -f"
