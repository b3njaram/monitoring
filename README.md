# JobbiSoft Fleet

A private technician dashboard for sold JobbiSoft Home appliances. Python 3.10+ standard library, SQLite, no cloud subscriptions. This repository is public: never commit customer records, credentials, screenshots containing client information, database files or SSH keys.

## Run on your private admin host

```bash
git clone https://github.com/b3njaram/monitoring.git
cd monitoring
python3 fleet.py
```

From the same host open http://127.0.0.1:8795 and sign in as admin using the generated password in ~/.local/share/jobbi-fleet/admin-password. From another computer use an authenticated SSH tunnel to the admin host: `ssh -N -L 8795:127.0.0.1:8795 USER@ADMIN_HOST`, then open the exact same loopback URL. Do not expose via public proxy, Funnel or port forwarding. Keep the data directory on encrypted private storage; back it up with SQLite's backup API and test restoration. Do not store passwords in notes. Use per-appliance SSH keys protected by a passphrase or hardware token and verify host keys out of band. The SSH command is copyable; the web application never reads private keys or opens a shell.

## Implemented

- Add/edit customer, location, contact, serial, date sold, free support months, warranty months, installed services, release, last verified backup date and notes.
- Separate calendar-month support and warranty expiry countdowns.
- Document customer permission for remote support; show a strict host-key-checking SSH command only when authorized.
- Plan one release across authorized appliances with active support. Deduplicated planned entries; revoking consent cancels planned work. There is no remote command execution.
- Local password authentication, exact loopback Host and Origin checks, CSRF token and HTML escaping.

## Next release gates

- Customer-approved outbound reporting agent, separate device identity and revocable enrollment; last seen, disk/RAID/temperature, services, backup and update telemetry.
- Support sessions via separate per-device access grants (no persistent shared root password). Keep records of consent and access, independent of warranty expiration.
- Signed immutable releases, explicit rollout approval, preflight disk/health/backup checks, canary batch, staged concurrency, post-update verification and rollback. Do not expose arbitrary shell execution or send commands from the browser. A plan is not an executed update.
- Add operator audit history, support cases, alerts, customer contact preferences, data export/deletion, tests and production qualification. No warranty promises beyond the actual written agreement.
