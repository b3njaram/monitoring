# JobbiSoft Fleet

A private technician dashboard for sold JobbiSoft Home appliances. Python 3.10+ standard library, SQLite, no cloud subscriptions. This repository is public: never commit customer records, credentials, screenshots containing client information, database files or SSH keys.

## Docker Compose deployment on the private admin host

```bash
git clone https://github.com/b3njaram/monitoring.git
cd monitoring
install -d -m 700 "$HOME/.local/share/jobbi-fleet"
printf 'FLEET_UID=%s\nFLEET_GID=%s\nFLEET_DATA=%s\n' "$(id -u)" "$(id -g)" "$HOME/.local/share/jobbi-fleet" > .env
docker compose up -d --build
docker compose ps
cat "$HOME/.local/share/jobbi-fleet/admin-password"
```

Sign in as admin at http://127.0.0.1:8795 through an SSH tunnel. Existing native fleet records are reused in the same private directory. No SSH keys, Docker socket or host home directory are mounted in the container. The host port is published only on IPv4 loopback; the app listens on the container interface internally. Do not attach untrusted containers to its network. The data directory must be owned by the configured non-root UID/GID, private and preferably encrypted. Back it up independently.

LAN access from your own computer: `ssh -N -L 8795:127.0.0.1:8795 osvaldoramirez@192.168.1.5`. For remote access, enroll the admin host and your own computer in your private Tailscale network, restrict access to the admin host's SSH port to your devices, then replace 192.168.1.5 with its Tailscale address or MagicDNS hostname. Do not expose port 8795 or SSH through public router port forwarding. Customer appliance access must be separately approved and revocable; do not enroll clients into an unrestricted personal network.

```bash
docker compose logs --tail=50
git pull --ff-only
docker compose up -d --build
```

The SSH command shown for a customer is for your technician terminal, not the container. Keep separate private SSH keys in your technician's SSH agent or ~/.ssh, verify host keys out of band, and never enter private keys/passwords into the registry.

## Implemented

- Add/edit customer, location, contact, serial, date sold, free support months, warranty months, installed services, release, last verified backup date and notes.
- Separate calendar-month support and warranty expiry countdowns.
- Document customer permission for remote support; show a strict host-key-checking SSH command only when authorized.
- Plan one release across authorized appliances with active support. Deduplicated planned entries; revoking consent cancels planned work. There is no remote command execution.
- Local password authentication, exact loopback Host and Origin checks, CSRF token and HTML escaping.

## Optional cross-network health reporting

After customer consent, issue a device-specific token on its registry card. Keep it private. On the owner host run `docker compose --profile reporting up -d --build`. The separate receiver exposes only a write endpoint, on host loopback port 8796. Check existing `tailscale serve status` and Funnel status. If port 17993 is unused and approved, use `sudo tailscale serve --bg --https=17993 http://127.0.0.1:8796` on the owner host. Restrict that private listener to authorized customer devices in your tailnet policy; never expose the admin UI or enable Funnel. From the customer appliance use its existing AIO `scripts/health-reporting.py INSTANCE enable --url https://OWNER.ts.net:17993/v1/health --appliance-id ID --apply`, enter the generated token at its hidden prompt, then test `scripts/health-reporting.py INSTANCE send`. Use the reviewed AIO reporting timer for periodic delivery. Tokens expire in 90 days and can be revoked independently of SSH consent. No report is a proof of live uptime; stale reports are labeled. Verify private routing and customer approval before production use.

## Next release gates

- Qualify the existing outbound AIO reporting agent against the new receiver from a separate tailnet device; extend measurements to per-service state and CPU/RAM. No customer device may see the admin interface.
- Support sessions via separate per-device access grants (no persistent shared root password). Keep records of consent and access, independent of warranty expiration.
- Signed immutable releases, explicit rollout approval, preflight disk/health/backup checks, canary batch, staged concurrency, post-update verification and rollback. Do not expose arbitrary shell execution or send commands from the browser. A plan is not an executed update.
- Add operator audit history, support cases, alerts, customer contact preferences, data export/deletion, tests and production qualification. No warranty promises beyond the actual written agreement.

## Direct private browser access (no SSH tunnel)

Set `FLEET_HTTPS_ORIGIN=https://YOUR-HOST.YOUR-TAILNET.ts.net:8795` in the local `.env` file. Rebuild with `docker compose up -d --build fleet`. After checking existing Serve/Funnel routes and restricting access to your administrator devices, run `sudo tailscale serve --bg --https=8795 http://127.0.0.1:8795`. Browse to the exact configured HTTPS origin. The app still requires its own password, rejects unapproved Host values and checks that POST Origin matches the specific Host. The Docker port remains on loopback. Never use Funnel or public forwarding. To remove just this route, run `sudo tailscale serve --https=8795 off`.
