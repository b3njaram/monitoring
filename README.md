# JobbiSoft Operations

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

- Add/edit customer, location, contact, date sold, free support months, warranty months, installed services (including Select all), release, last verified backup date and notes. Fleet generates a stable asset ID for new and previously unnumbered appliances; existing serials are preserved.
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


## Fleet discovery and responsive workspace

The dashboard has Overview, Appliances, Discovery, Hardware and individual appliance pages. Coverage is set on each appliance; existing configured defaults are retained. Discovery drafts have no invented customer name or sale date; fill these in before converting a draft into a registered appliance. Existing data remains in the same SQLite database.

Run this on the admin Linux host (outside Docker):

```bash
cd ~/monitoring
git pull --ff-only
docker compose up -d --build
bash install-discovery-worker.sh
sudo loginctl enable-linger "$USER"
```

Only customer-authorized SSH aliases whose literal name starts with jobbi-client- are eligible. Example in the admin user's ~/.ssh/config:

```sshconfig
Host jobbi-client-example
    HostName customer-device.customer-tailnet.ts.net
    User jobbi
    IdentityFile ~/.ssh/customer-example
    IdentitiesOnly yes
```

Verify the actual host key out of band and establish noninteractive key-based SSH before running discovery. Do not bypass host-key validation. Aliases may also be explicitly listed in ~/.config/jobbi-fleet/discovery-hosts (one approved alias per line). The host worker runs the fixed read-only probe only after a Scan button request. It checks for an AIO release signature under /srv/jobbi-data and Docker service labels; no passwords, media files, or arbitrary remote commands are collected. A device with multiple releases or an unsupported installation path is deliberately not imported. The dashboard container has no SSH keys or Docker socket. The timer only processes explicit queued requests; it does not run continuous scans. Revoke access on the remote host and remove its alias when consent ends. A discovered device does not imply permission to administer it.

Check worker status with systemctl --user status jobbi-fleet-discovery.timer and journalctl --user -u jobbi-fleet-discovery.service. Run python3 discover_host.py manually to process a queued request if systemd is not available. A scan can be refreshed from the Discovery page.

Release planning is still separate from actual remote execution.

## Outbound management agent (independent customer networks)

The receiver profile now supports single-use enrollment invitations (24 hours), device-scoped bearer credentials (365 days), outbound health reports and revocation. Generate an invitation in Discovery. A new enrollment creates an unassigned draft; completing the record links the agent without granting SSH or update access. No customer personal files or credentials are collected. Device authorization is independent of SSH. Keep the admin port 8795 private. Publish **only** receiver port 8796 through a TLS reverse proxy or Cloudflare Tunnel at the chosen management hostname. Restrict proxy paths to /v1/enroll, /v1/agent/health and /v1/agent/revoke, POST only, apply rate/body limits, and never proxy the admin site. This is an opt-in reporting phase, not an update runner or remote shell. See AIO agent instructions. Revoke the agent from the registry or customer appliance. Expired credentials require re-enrollment and technician reconciliation.

Before publishing an agent receiver, set `FLEET_RECEIVER_MODE=agent-only` in the local `.env` and run `docker compose --profile reporting up -d --build`. This explicitly disables the legacy private reporting endpoint on that listener. If you still use legacy reporting, keep it on a separate private listener instead; do not expose it publicly. Configure the Cloudflare published hostname `fleet-api.jobbisoft.com.mx` to `http://127.0.0.1:8796` when cloudflared runs on the Mac Mini host, not inside another container. Restrict access to the three POST routes with request limits at the edge. GET returns 404 by design; do not expose the API until these checks and the customer network test are complete.

## Hardware sourcing and appliance removal

The Hardware section uses the existing AIO sourcing reports. On the host, run `bash install-hardware-worker.sh /absolute/path/to/AIO` after setting up AIO's existing DealCompare virtualenv and credentials. The timer imports saved reports and only searches when an administrator explicitly requests a search; it does not buy anything. All credentials stay on the host. Remove an appliance from its detail page by typing REMOVE; this revokes both reporting credentials, cancels pending rollouts and keeps an inactive historical record. No customer files are deleted.

For a customer-specific search, export the JSON configuration from the quote calculator, then paste it into Hardware → Match a customer quote. Fleet recalculates the workload and proposes an existing sourcing profile only when storage and RAM fit. The quote is not stored or sent to suppliers. Custom requirements and customer-supplied hardware are explicitly marked for review; the final CPU, SSD, graphics and bay compatibility must be checked before purchasing.

## Cross-network SSH support pilot

Configure a separate internet-reachable SSH relay before enabling the feature. Set FLEET_SSH_RELAY_HOST, FLEET_SSH_RELAY_PORT and FLEET_SSH_JUMP_USER in the local Compose environment; rebuild Fleet and receiver together. In an enrolled, support-authorized appliance record, enter the manually provisioned unique loopback relay port and dedicated support username. Follow AIO docs/SSH-SUPPORT.md for per-appliance keys, restricted relay accounts, host-key verification, loopback-only support SSH, and customer approval. Fleet receives only authenticated session metadata and offers a copyable SSH command while the reported session is unexpired. It does not operate the relay, start sessions, verify live connectivity, issue shell commands, or stop an existing session remotely. Customer stop/expiry closes the local tunnel. No private key is stored in Fleet. Keep the administrator dashboard private. The existing public receiver still exposes only authenticated reporting endpoints.

## Customer-approved remote maintenance

The paired AIO pilot supports a fixed maintenance queue with local owner approval for diagnostics, restart, update checks, supported vendor updates, backup and host status. Requests expire after 30 minutes. Fleet cannot send commands, credentials or arbitrary URLs. The customer polls Owner Tools and approves or rejects the exact request. No automatic replay of a claimed operation is allowed. Deploy both receiver and dashboard together; extend the public receiver's POST-only allowlist to /v1/agent/ssh-support and /v1/agent/maintenance. Do not expose the admin dashboard or raw SSH ports of customers.

## Dedicated VPS provisioning (Ubuntu)

Use a fresh, dedicated Ubuntu VPS, not the Mac mini or an existing shared server. Install openssh-server and Python 3 using the VPS's signed OS repositories. Point a DNS-only hostname at the VPS; allow the selected relay TCP port (default 2222) in the provider firewall. The existing system SSH port is not modified. Keep the VPS patched and restrict its administration to your own keys. Do not expose ports 20000–59999; reverse listeners bind to loopback.

On the VPS, from an independently verified checkout of this repository:

    sudo python3 provision_relay.py init --host relay.example.com --port 2222 --confirm

Verify the returned relay host public key independently. On each enrolled appliance, the owner runs the AIO prepare command described in docs/SSH-SUPPORT.md and sends the public JSON via a trusted channel. Generate an Ed25519 technician key on the technician computer for this customer (keep its private key there). Transfer only its public key and the appliance prepare JSON to the VPS administrator, then:

    sudo python3 provision_relay.py assign --prepared prepared.json --technician-key technician.pub --confirm

Transfer the returned public assignment to the owner and import it in the matching private Fleet device record. Set FLEET_SSH_RELAY_HOST and FLEET_SSH_RELAY_PORT in the private Compose environment; the old shared FLEET_SSH_JUMP_USER is not required for imported assignments. The owner applies the assignment using the local AIO provisioning tool. Verify both public host keys out of band and add them to the technician known_hosts file before using the generated command. Use the appropriate technician IdentityFile for both the jump and support target (for example a trusted SSH config per appliance); no private key is stored in Fleet.

This provisions isolated key-only device and jump accounts with distinct loopback-only port grants, no shell, agent forwarding or PTY on the VPS. The automated appliance SSH endpoint only provides a fixed read-only diagnostic, while changes are made through the separately approved maintenance queue. No unattended support starts at boot. Revoke a VPS assignment using sudo python3 provision_relay.py revoke --agent AGENT_ID --confirm; this removes its relay keys, terminates dedicated user processes and retains the port reservation. Also revoke enrollment and stop the active session locally. Existing sessions must be verified closed; no automatic physical connectivity claim is made. An actual VPS, DNS/firewall, customer consent and cross-network tests are still required.

## Mac mini / Cloudflare Tunnel relay (no VPS)

On a Linux Mac mini running the existing Fleet origin and cloudflared, initialize a new dedicated relay with `sudo python3 provision_relay.py init --host relay.jobbisoft.com.mx --port 2222 --transport cloudflare --confirm`. This binds only 127.0.0.1:2222 and never changes the host's normal SSH service. Use an SSH published application route in the existing Cloudflare tunnel, hostname `relay.jobbisoft.com.mx`, service `ssh://127.0.0.1:2222`. Do not open any router/firewall ports. This public transport relies on the dedicated relay's per-device OpenSSH keys and pinned host keys; it does not grant shell access. No Cloudflare Access service credential is included; an interactive Access policy will prevent unattended appliance connections. Review a separate per-device Access service-token design before enabling such a policy. Do not expose Fleet admin or ordinary host SSH. Set `FLEET_SSH_RELAY_TRANSPORT=cloudflare`, `FLEET_SSH_RELAY_HOST=relay.jobbisoft.com.mx` and `FLEET_SSH_RELAY_PORT=2222` in the existing Fleet `.env`, rebuild fleet and receiver, and use the existing assignment workflow. Technician workstation needs cloudflared on PATH. Appliance supports the paired AIO transport revision. Port 2222 is the origin/host-key namespace; internet traffic uses HTTPS 443. Verify host keys, revoke keys as before, and qualify real sessions across two networks. Cloudflare can interrupt long-lived WebSockets; no auto-reconnect is enabled. Mac mini power/internet loss affects support only. Do not convert an existing relay installation by rerunning init; migration requires a reviewed stop/configuration change.

## Standing support and signed remote management updates

Matching AIO releases offer explicit standing administrative authorization in Owner Tools, separate from Fleet health consent. A customer grants this once and can revoke it locally. The per-device technician key can use a normal shell and sudo while this authorization is active; the existing short Fleet session record becomes a renewable access lease, not a new per-connection approval. The relay remains Cloudflare-backed and does not expose customer SSH listeners. No Tailscale customer account is required.

After saving the independently verified public assignment as a private local JSON file, keep the corresponding unique technician key on your workstation. Use the Fleet-generated SSH command with the verified known-hosts entries, or use the signed host update delivery tool:

    python3 deploy_host_update.py --assignment customer-assignment.json --identity ~/.ssh/customer-ed25519 --signing-public-key release-public.pem --package reviewed-package --confirm

The three package files must already be created and signed using AIO docs/HOST-UPDATES.md. The tool verifies the package locally, pins both SSH host keys, uploads only the three fixed filenames to a unique private temporary directory, invokes the appliance's existing signature-verifying bootstrap, and shows its status. It does not reboot unless `--activate` is explicitly supplied. Reconnect after reboot and check the actual installed revision and service health. Neither the signing private key nor technician private SSH key is sent to Fleet or the customer appliance. The trusted release public key must already be installed on the appliance. No unsigned hotfix, arbitrary web shell, or web upload route is introduced.

This is a pilot: verify authorization, reconnection, isolation, revocation, real SFTP, signed update activation and rollback on a disposable appliance before customer deployment.

For graphical staging, launch `python3 host_update_gui.py` on the trusted technician workstation with Python Tk, OpenSSH, OpenSSL and cloudflared installed. Fleet shows the launch command on a Cloudflare-assigned appliance with an active reported lease. Select the verified assignment, matching technician key, trusted release public key and signed package directory. The dialog shows the full appliance ID, relay, base, target and sequence before staging. It uses the existing pinned SSH delivery path and requires customer-authorized standing administration. Use Owner Tools to restart and verify the update during the agreed maintenance window.

From a technician network separate from the appliance hotspot, run `python3 qualify_connection.py --assignment VERIFIED_ASSIGNMENT.json --identity TECHNICIAN_KEY --phase before-approval --output before-approval.json`. Repeat with a new output path for each phase including temporary support, standing approval, reboot, stop, expiry and revocation as applicable. The reports record a narrow read-only observation without saving the SSH transcript or credentials. A connection failure alone cannot distinguish an authorization change from an outage. Pair denial observations with evidence that the relay is still reachable, and keep the physical and application checks in AIO's hardware qualification guide.

Fleet maintenance requests can be scheduled for a UTC window up to 30 days ahead. A scheduled request appears in Owner Tools when its 30-minute window opens. It requires the customer's approval and remains single-use. On a rollout that names a full commit SHA, request post-update verification from the rollout card and read the appliance's outcome there. The verification checks the installed revision, the expected application inventory and reported service health. It tracks a rollout following a separately staged update or rollback. The Service Events request returns counts from an approved service's recent logs without transmitting message bodies.

Use Prepare Host Rollback to request a rollback for an exact currently installed host commit. The customer approves preparation in Owner Tools. Activation requires a separate restart on the appliance.

Create rollout plans using an exact published tag such as `jobbi-home-v1.0.0` and select up to 25 plans to request package installation. Fleet schedules an individual request per enrolled appliance and records outcomes independently. Appliances use the existing compatible-release, immutable-image, backup and cutover checks. A request can run under a customer grant for that exact tag or receive individual approval. Unknown or unpublished packages fail closed.

Use Host Activate after staging to request a restart into the exact signed target. For a prepared rollback, specify the retained revision. The customer approves the restart in Owner Tools. The Fleet request records restart acceptance when reachable. Request Host Verify after reboot to confirm the observed revision and application health.

### Quick SSH setup (no manual JSON transfers)

For a new customer appliance, use the technician's trusted workstation during
installation (or while the appliance's normal administrative SSH is reachable).
The relay and Fleet services run on the same Linux host, as in the Mac mini
deployment. Both normal administrative SSH host keys must already be verified;
the tool refuses unknown or changed host keys. The appliance must already be
enrolled in Fleet, attached to the authorized customer record, and have the
owner's permission for SSH provisioning. The dedicated relay and Cloudflare
route (if applicable) must already be initialized as described above.

Update the Fleet checkout on the relay and rebuild the existing services, without
replacing its private data:

    cd ~/monitoring
    git pull --ff-only
    docker compose --profile reporting up -d --build fleet receiver

On the technician workstation, clone or update the monitoring checkout, then run
one command. Replace the example login addresses as appropriate:

    python3 quick_ssh.py --appliance owner@192.168.1.214 --relay admin@macmini2012

Use `--instance /exact/installed/instance` for a non-pilot installation and
`--fleet-dir /exact/relay/checkout` if the relay checkout is not ~/monitoring.
The tool prompts for explicit authorization and the existing sudo credentials
on the two SSH connections as needed. It generates a per-appliance technician
key locally (choose a passphrase), exchanges only public provisioning data,
allocates the listener, imports it into Fleet, configures the isolated appliance
listener and writes a dedicated local SSH config with both pinned host keys.
No root network enrollment API or service token is introduced. There is no need
to paste any JSON or open customer router ports.

On the appliance, refresh Owner Tools > SSH support and grant standing full
administrator access once **only if the owner explicitly agrees**. The tool
does not grant standing access, start a tunnel or enable it on behalf of the
customer. Once the authorized tunnel reports active, use the printed connection
command or Fleet's Copy quick SSH command. Test from another network. Revocation
and the advanced/manual provisioning path remain unchanged.

If setup fails, the command stops; an exact previously provisioned relay
assignment can be resumed, but missing/revoked keys, mismatched identities or
partially configured appliance listeners require local review. Do not delete
existing keys or reset customer permissions simply to retry. The workstation
private key stays under ~/.ssh/jobbi-support/<agent>/ (or the explicitly chosen
local key), not on the relay or Fleet container.


### Guided cross-network SSH setup

On the existing relay/Fleet host, rebuild Fleet and receiver, then run
`bash install-guided-relay.sh` as the normal operator (sudo is required for
the root-owned worker). This assumes the existing dedicated relay is configured
and running. The timer processes public assignment requests; it does not start
customer tunnels. Re-run the installer after updating worker code.

Open an enrolled appliance in Fleet and select **Set up SSH support**. In Owner
Tools, check guided setup, approve sending public keys, then check again and
approve the authenticated assignment before enabling access.
Start a temporary diagnostic session separately in Owner Tools. Fleet's explicit
test button checks that session using the locally generated technician key.
Existing manually provisioned assignments retain their keys; if the private
technician key is on another workstation, Fleet cannot test with it.

Retry an interrupted setup from the same appliance. Removed and revoked
appliances' relay assignments are retired only after their dedicated listener
is gone; revoked but nonremoved appliances retain their reservation.

### Unattended administrator maintenance
Guided setup trusts the authenticated Fleet enrollment HTTPS channel for initial
assignment, checks the appliance public keys, and uses strict SSH host-key
checking at connection time. Customers do not compare fingerprints manually.
After configuration, the owner can explicitly **Allow remote administrator
access** in Owner Tools once. This permits root access until revoked; the
appliance reports its current authorization and tunnel availability periodically.
The enrollment must remain valid. For a Mac-mini-managed key, Fleet exposes
`sudo jobbi-connect AGENT_ID` when the owner-authorized admin heartbeat is
current. Run on the relay host (or SSH into that host first). No private keys
are exported or browser shell provided. The command pins the appliance host
key, checks the current assignment, and opens `sudo -n -i` on the appliance.
Connection attempts and command exit status are listed in Fleet; these are not
a complete audit of remote commands or all SSH clients. Existing manual keys
stay on their original technician workstation. Owners can revoke at any time.

### Overview: update several appliances

Open **Overview → Appliances** (or use the **Update appliances** shortcut), select individual eligible devices or use **Update all**. The same list includes **Open**, **Edit**, reported health, support, release, storage and installed services for each appliance. Fleet queues a separate authenticated `vendor-update:all` maintenance request for each selected device. All means every currently eligible registered appliance (including unchecked ones); revoked, unauthorized, unenrolled, expired and busy agents are skipped. The existing device updater selects compatible approved application releases and verified stable vendor updates, rather than pulling arbitrary repository commits. Appliances may require local owner approval; unclaimed requests expire after 30 minutes. The activity list distinguishes pending, claimed, succeeded, failed, cancelled, rejected, expired and unknown results. An update request is not proof of installation. Exact release planning and historical verification remain under **Advanced release requests**. Signed host-management updates and reboots are separate.

Software update requests use the existing enrollment and owner consent rules, without an active paid support requirement. Support/warranty dates are recorded separately and this does not extend those agreements or certify indefinite compatibility.

## JobbiSoft Operations (upgrade from Fleet + Business)

Fleet is now the Operations console on the same port 8795, same authentication
and same data directory. Customers may be linked to multiple appliances; existing
appliance/agent IDs, enrollment, reporting, update and relay authorization are
unchanged. New priced appliances create orders automatically unless there is an
existing unlinked order to review. The hardware quote can prefill a new order for
confirmation. Orders, receipts, component warranties and actual order expenses
are native records in Fleet's SQLite database. USD and MXN are reported separately.

One-time migration on the existing Mac Mini, **before starting the new image**:

```bash
systemctl --user disable --now jobbi-business.service
cd "$(docker inspect --format '{{ index .Config.Labels "com.docker.compose.project.working_dir" }}' monitoring-fleet-1)"
git pull --ff-only
docker compose build fleet
bash migrate-business.sh
docker compose up -d --wait fleet
```

The migration snapshots both ledgers into a timestamped private directory in
`~/.local/share/jobbi-business/operations-backups`. Original Business files are
not removed. On success it imports orders, cash, component warranties and
installation history without reactivating obsolete support workflows. Unlinked
legacy orders remain separate until reviewed; only exact existing Fleet
references are linked. The old ledger's totals are checked by currency. Existing
non-Operations Business settings, support cases and sourcing history remain in
the original backup. Import is transactional and idempotent; do not start the
new console before initial import. If there is deliberately no Business ledger,
use `bash migrate-business.sh --no-legacy`; otherwise supply its real path.

Customer documents are non-fiscal PDFs and neither record nor initiate external
payments. The profitability view shows recorded costs/contribution only, not
audited accounting or tax profit. Fleet's installed-service selection and
customer-authorized update workflow remain unchanged.
