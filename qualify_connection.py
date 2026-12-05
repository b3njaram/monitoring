#!/usr/bin/env python3
"""Capture a read-only observation from an authorized Fleet technician network."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import tempfile

from deploy_host_update import assignment, config_file

DIAGNOSTIC_MARKER = 'JobbiSoft temporary support connection established'


def outcome(result):
    """Record only known indicators. A failed connection alone proves no policy."""
    if result.returncode == 0:
        first = result.stdout.splitlines()
        if first == ['0']:
            return 'standing-admin-observed'
        if first and first[0] == DIAGNOSTIC_MARKER:
            return 'temporary-diagnostics-observed'
        return 'unexpected-command-output'
    if 'Host key verification failed' in result.stderr or 'REMOTE HOST IDENTIFICATION HAS CHANGED' in result.stderr:
        return 'host-key-check-failed'
    if 'Connection refused' in result.stderr:
        return 'connection-refused'
    if 'Permission denied (publickey)' in result.stderr:
        return 'public-key-denied'
    return 'connection-unverified'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--assignment', type=Path, required=True)
    parser.add_argument('--identity', type=Path, required=True)
    parser.add_argument('--phase', required=True, choices=('before-approval','temporary','standing',
                                                           'after-reboot','after-stop','after-expiry','after-revocation'))
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with args.assignment.open('rb') as stream:
        raw = stream.read(16385)
    if len(raw) > 16384:
        parser.error('Assignment too large')
    device = assignment(json.loads(raw))
    with tempfile.TemporaryDirectory(prefix='jobbi-connection-', dir='/tmp') as tmp:
        config = config_file(device, args.identity, Path(tmp))
        try:
            result = subprocess.run(['ssh','-F',str(config),'appliance','sudo -n /usr/bin/id -u'],
                                    capture_output=True, text=True, timeout=50)
            observed = outcome(result)
        except subprocess.TimeoutExpired:
            observed = 'connection-unverified'
    report = {'schema':1,'at':datetime.now(timezone.utc).isoformat(),'agent':device['agent'],
              'phase':args.phase,'observation':observed}
    with args.output.open('x') as stream:
        json.dump(report, stream, indent=2)
        stream.write('\n')
    print(observed)


if __name__ == '__main__':
    main()
