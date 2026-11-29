#!/usr/bin/env bash
set -euo pipefail
[[ $(id -u) != 0 ]] || { echo "Run as the private admin host user, not root"; exit 1; }
root="$(cd "$(dirname "$0")" && pwd)"
data="$HOME/.local/share/jobbi-fleet"
[[ -d "$data" ]] || { echo "Start the fleet container first"; exit 1; }
[[ "$root" =~ ^/[A-Za-z0-9_./-]+$ && "$data" =~ ^/[A-Za-z0-9_./-]+$ ]] || { echo "Use paths without spaces"; exit 1; }
mkdir -p "$HOME/.config/systemd/user" "$HOME/.config/jobbi-fleet"
chmod 700 "$HOME/.config/jobbi-fleet"
cat > "$HOME/.config/systemd/user/jobbi-fleet-discovery.service" <<EOF
[Unit]
Description=JobbiSoft approved SSH discovery worker
[Service]
Type=oneshot
UMask=0077
Environment=JOBBI_FLEET_DATA=$data
ExecStart=/usr/bin/python3 $root/discover_host.py
TimeoutStartSec=330
EOF
cat > "$HOME/.config/systemd/user/jobbi-fleet-discovery.timer" <<EOF
[Unit]
Description=Check for explicitly requested Fleet discovery scans
[Timer]
OnBootSec=10s
OnUnitInactiveSec=10s
[Install]
WantedBy=timers.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now jobbi-fleet-discovery.timer
echo "Worker enabled. For operation without an interactive login, enable lingering for this user."
