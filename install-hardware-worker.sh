#!/usr/bin/env bash
set -euo pipefail
[[ $(id -u) != 0 && $# = 1 ]] || { echo "Usage: bash install-hardware-worker.sh /path/to/AIO (non-root)"; exit 1; }
root="$(cd "$(dirname "$0")" && pwd)"
aio="$(cd "$1" && pwd)"
data="$HOME/.local/share/jobbi-fleet"
[[ -d "$data" && -f "$aio/business/sourcing/search.py" ]] || { echo "Start Fleet and locate AIO first"; exit 1; }
for path in "$root" "$aio" "$data"; do [[ "$path" =~ ^/[A-Za-z0-9_./-]+$ ]] || exit 1; done
mkdir -p "$HOME/.config/systemd/user"
cat > "$HOME/.config/systemd/user/jobbi-fleet-hardware.service" <<EOF
[Unit]
Description=Process explicitly requested Fleet hardware searches
[Service]
Type=oneshot
UMask=0077
Environment=JOBBI_FLEET_DATA=$data
ExecStart=/usr/bin/python3 $root/hardware_worker.py --aio $aio
TimeoutStartSec=360
EOF
cat > "$HOME/.config/systemd/user/jobbi-fleet-hardware.timer" <<EOF
[Unit]
Description=Import saved hardware reports and process operator-requested searches
[Timer]
OnBootSec=10s
OnUnitInactiveSec=20s
[Install]
WantedBy=timers.target
EOF
systemctl --user daemon-reload
systemctl --user enable --now jobbi-fleet-hardware.timer
