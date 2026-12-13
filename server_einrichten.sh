#!/bin/bash
# Richtet den Firo-Orakel-Bot auf einem Ubuntu-Server ein (läuft dauerhaft als Dienst).
set -e
DIR="$(cd "$(dirname "$0")" && pwd)"
sudo apt-get update -q
sudo apt-get install -y -q python3-venv python3-pip ffmpeg
python3 -m venv "$DIR/.venv"
"$DIR/.venv/bin/pip" install -q --upgrade pip
"$DIR/.venv/bin/pip" install -q -r "$DIR/requirements.txt"
chmod 600 "$DIR/config.env"

sudo tee /etc/systemd/system/firo-orakel.service >/dev/null <<SVC
[Unit]
Description=Firo-Orakel Telegram-Bot
After=network-online.target
Wants=network-online.target

[Service]
User=$USER
WorkingDirectory=$DIR
ExecStart=$DIR/.venv/bin/python -W ignore $DIR/orakel.py
Restart=always
RestartSec=30
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
SVC
sudo systemctl daemon-reload
sudo systemctl enable --now firo-orakel
echo "Fertig. Status: sudo systemctl status firo-orakel   Log: journalctl -u firo-orakel -f"
