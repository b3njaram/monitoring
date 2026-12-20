#!/bin/bash
# One-time local relay administrator setup. No network or customer access.
set -euo pipefail
cd "$(dirname "$0")"
[[ $(id -u) != 0 ]] || { echo 'Run as your regular Fleet operator; sudo will be requested.'; exit 1; }
id=$(docker compose ps -q fleet)
[[ -n "$id" ]] || { echo 'Start Fleet first.'; exit 1; }
name=$(docker inspect --format '{{.Name}}' "$id"); name=${name#/}
[[ "$name" =~ ^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$ ]] || exit 1
sudo test -f /etc/jobbi-relay/settings.json
sudo systemctl is-active --quiet jobbi-relay.service
sudo install -d -m 0755 /usr/local/lib/jobbi-guided-relay
sudo install -o root -g root -m 0644 provision_relay.py guided_relay_worker.py managed_host_update.py deploy_host_update.py /usr/local/lib/jobbi-guided-relay/
sudo tee /etc/systemd/system/jobbi-guided-relay.service >/dev/null <<EOF
[Unit]
Description=JobbiSoft guided SSH public assignment worker
After=docker.service jobbi-relay.service
Requires=docker.service jobbi-relay.service
[Service]
Type=oneshot
UMask=0077
ExecStart=/usr/bin/python3 /usr/local/lib/jobbi-guided-relay/guided_relay_worker.py --container $name
TimeoutStartSec=120
EOF
sudo tee /etc/systemd/system/jobbi-guided-relay.timer >/dev/null <<'EOF'
[Unit]
Description=Process explicitly requested guided SSH setup
[Timer]
OnBootSec=15s
OnUnitInactiveSec=15s
[Install]
WantedBy=timers.target
EOF
sudo tee /usr/local/bin/jobbi-connect >/dev/null <<EOF
#!/bin/bash
set -euo pipefail
[[ \$# = 1 ]] || { echo 'Usage: sudo jobbi-connect APPLIANCE_AGENT_ID' >&2; exit 2; }
exec /usr/bin/python3 /usr/local/lib/jobbi-guided-relay/guided_relay_worker.py --container $name --connect "\$1"
EOF
sudo chown root:root /usr/local/bin/jobbi-connect
sudo chmod 0755 /usr/local/bin/jobbi-connect
sudo tee /usr/local/bin/jobbi-deploy >/dev/null <<EOF
#!/bin/bash
set -euo pipefail
exec /usr/bin/python3 /usr/local/lib/jobbi-guided-relay/managed_host_update.py --container $name "\$@"
EOF
sudo chown root:root /usr/local/bin/jobbi-deploy
sudo chmod 0755 /usr/local/bin/jobbi-deploy
sudo systemctl daemon-reload
sudo systemctl enable --now jobbi-guided-relay.timer
echo 'Guided relay worker installed. Open Fleet to request setup.'
