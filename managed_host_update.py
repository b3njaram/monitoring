#!/usr/bin/env python3
"""Deliver a signed management package using the Mac mini's existing relay identity."""
import argparse, os, subprocess, sys
from pathlib import Path
import provision_relay as relay
from guided_relay_worker import call, technician
from deploy_host_update import deliver

def deploy(container, agent, package, public, activate=False):
    if not relay.ID.fullmatch(agent):raise ValueError('Invalid appliance identity')
    assignment=call(container,'admin-connect',{'agent':agent})
    result='failed'
    try:
        saved=relay.read_json(relay.ROOT/'assignments'/agent,True)
        if saved!=assignment or saved['agent']!=agent:raise ValueError('Relay assignment differs')
        if not (relay.ROOT/'guided-technicians'/agent/'id_ed25519').is_file():raise ValueError('Original technician identity required')
        private,key=technician(agent)
        if key!=relay.key(saved['technician_key']):raise ValueError('Technician identity differs')
        if call(container,'admin-check',{'agent':agent})!=assignment:raise ValueError('Assignment changed')
        deliver(assignment,private,public,package,activate,local_relay=True,guarded=True)
        result='completed'
    finally:
        try:call(container,'admin-exit',{'agent':agent,'result':result})
        except (OSError,ValueError,subprocess.SubprocessError):print('Fleet exit event unavailable.',file=sys.stderr)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--container',required=True);p.add_argument('agent')
    p.add_argument('--package',type=Path,required=True);p.add_argument('--signing-public-key',type=Path,required=True)
    p.add_argument('--activate',action='store_true');p.add_argument('--confirm',action='store_true')
    a=p.parse_args()
    if os.geteuid()!=0 or not a.confirm:p.error('Run as local relay administrator and confirm the maintenance window')
    os.umask(0o077)
    deploy(a.container,a.agent,a.package,a.signing_public_key,a.activate)
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as e:sys.exit('Deployment stopped: '+str(e))
