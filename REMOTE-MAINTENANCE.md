# Mac mini remote administrator maintenance

On macmini2012, update the existing Fleet checkout without overwriting local
configuration or its database:

    cd ~/monitoring
    git fetch origin main
    git switch main
    git merge --ff-only origin/main
    docker compose --profile reporting up -d --build fleet receiver
    bash install-guided-relay.sh

The last command installs the host-only helpers and leaves the existing relay
assignment registry, keys and support scope intact. It does not touch other
Cloudflare applications. The dedicated relay must already be running.

Open an enrolled appliance in Fleet, set up SSH support and have the owner grant
standing administration once. Copy the administrator SSH command:

    sudo jobbi-connect APPLIANCE_AGENT_ID

The terminal is an administrator shell on the appliance. Read status and use its
maintenance commands (see AIO docs/REMOTE-ADMIN-MAINTENANCE.md). No ThinkPad clone
or manual assignment JSON is needed for guided assignments with the key on the
Mac mini. Legacy assignments still require their original technician key;
do not silently overwrite it.

For a signed management update, obtain the three-file bundle from the trusted
offline signer and the independently trusted public key. The private signing key
never belongs on this host. Stage:

    sudo jobbi-deploy APPLIANCE_AGENT_ID --package /path/to/signed-package --signing-public-key /path/to/host-update.pub --confirm

Then, when the appliance guard is installed and the maintenance window permits
a reboot, add `--activate` to the same command. Reconnect after boot and verify
the installed revision and guard status. If an SSH connection interrupts after
staging, rerun the same command; exact staged and installed transactions are
recognized. The first upgrade from older host software must stage, reboot using
the existing bootstrap, and install the guard once as described in the AIO docs.
No ISO flash is necessary for the management code update.

The helpers are local administrator commands, not a Fleet web shell. Fleet records
requests and exits for these helper connections; appliance sshd records its actual
logins. A root shell is trusted full-administrator access, not command-by-command
approval. Owner revocation is still supported.
