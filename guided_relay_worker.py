#!/usr/bin/env python3
"""Host-only bounded worker: public assignment exchange and explicit diagnostic tests."""
import argparse,json,os,re,stat,subprocess,tempfile,sys
from pathlib import Path
import provision_relay as relay

def call(container,action,data=None):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}',container):raise ValueError('Invalid Fleet container')
    p=subprocess.run(['/usr/bin/docker','exec','-i',container,'python','/app/guided_ssh_cli.py',action],
                     input=json.dumps(data or {}),text=True,capture_output=True,timeout=30)
    if p.returncode:raise ValueError('Fleet did not accept '+action)
    return json.loads(p.stdout)

def technician(agent):
    if not relay.ID.fullmatch(agent):raise ValueError('Invalid agent')
    directory=relay.ROOT/'guided-technicians';relay.directory(directory,0o700)
    folder=directory/agent;relay.directory(folder,0o700)
    private=folder/'id_ed25519'
    if not private.exists() and not private.is_symlink():
        relay.run('/usr/bin/ssh-keygen','-q','-t','ed25519','-N','','-f',str(private))
    st=private.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_mode&0o077:raise ValueError('Invalid local technician identity')
    public=relay.key(subprocess.check_output(['/usr/bin/ssh-keygen','-y','-f',str(private)],text=True,timeout=10))
    return private,public

def provision(job):
    p=relay.validate_prepare(job['prepared']);agent=p['agent']
    if agent!=job['agent']:raise ValueError('Wrong prepared identity')
    path=relay.ROOT/'assignments'/agent
    if path.exists():
        old=relay.read_json(path,True)
        # A manually provisioned appliance retains its original technician key.
        # Never silently replace it with a new private key on the host.
        pub=relay.key(old['technician_key'])
        private=relay.ROOT/'guided-technicians'/agent/'id_ed25519'
        local=False
        if private.exists():
            _,own=technician(agent);local=own==pub
    else:
        _,pub=technician(agent);local=True
    assignment=relay.assign(p,pub,resume=True,reserved=job['reserved'])
    return assignment,local

def test_connection(job):
    agent=job['agent'];assignment=job['assignment']
    if not relay.ID.fullmatch(agent):raise ValueError('Invalid test agent')
    saved=relay.read_json(relay.ROOT/'assignments'/agent,True)
    if saved!=assignment:raise ValueError('Relay assignment differs')
    private,public=technician(agent)
    if public!=relay.key(saved['technician_key']):raise ValueError('Original technician key required')
    alias='jobbi-support-'+agent
    with tempfile.TemporaryDirectory(prefix='jobbi-ssh-test-') as tmp:
        known=Path(tmp)/'known_hosts';known.write_text(alias+' '+relay.key(saved['appliance_host_key'])+'\n')
        args=['/usr/bin/ssh','-F','/dev/null','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','UpdateHostKeys=no','-o','GlobalKnownHostsFile=/dev/null','-o','UserKnownHostsFile='+str(known),'-o','HostKeyAlias='+alias,'-o','ForwardAgent=no','-o','ConnectTimeout=8','-i',str(private),'-p',str(saved['forward_port']),'jobbi-support@127.0.0.1','/bin/false']
        p=subprocess.run(args,capture_output=True,text=True,timeout=15)
        if p.returncode==0 and 'JobbiSoft temporary support connection established' in p.stdout:
            return 'Temporary diagnostic connection verified from relay.'
        return 'Test failed: confirm owner temporary session and Cloudflare connectivity.'

def connect_admin(container,agent):
    if not relay.ID.fullmatch(agent):raise ValueError('Invalid appliance identity')
    if not sys.stdin.isatty() or not sys.stdout.isatty():raise ValueError('Run from a trusted interactive Mac mini terminal')
    assignment=call(container,'admin-connect',{'agent':agent})
    result='failed'
    try:
        saved=relay.read_json(relay.ROOT/'assignments'/agent,True)
        if saved!=assignment or saved['agent']!=agent:raise ValueError('Relay assignment differs')
        if not (relay.ROOT/'guided-technicians'/agent/'id_ed25519').is_file():raise ValueError('Original technician identity required')
        private,public=technician(agent)
        if public!=relay.key(saved['technician_key']):raise ValueError('Technician identity differs')
        alias='jobbi-support-'+agent
        with tempfile.TemporaryDirectory(prefix='jobbi-ssh-admin-') as tmp:
            known=Path(tmp)/'known_hosts';known.write_text(alias+' '+relay.key(saved['appliance_host_key'])+'\n')
            args=['/usr/bin/ssh','-F','/dev/null','-tt','-o','BatchMode=yes','-o','IdentitiesOnly=yes',
                  '-o','StrictHostKeyChecking=yes','-o','UpdateHostKeys=no','-o','GlobalKnownHostsFile=/dev/null',
                  '-o','UserKnownHostsFile='+str(known),'-o','HostKeyAlias='+alias,'-o','ForwardAgent=no',
                  '-o','ForwardX11=no','-o','ClearAllForwardings=yes','-o','ConnectTimeout=10','-i',str(private),
                  '-p',str(saved['forward_port']),'jobbi-support@127.0.0.1','sudo -n -i']
            # This path is local-terminal only, never a Fleet web shell.
            # Recheck authorization immediately before connecting.
            if call(container,'admin-check',{'agent':agent})!=assignment:raise ValueError('Assignment changed')
            code=subprocess.run(args).returncode
            if code==0:result='completed'
            return code
    finally:
        try:call(container,'admin-exit',{'agent':agent,'result':result})
        except (OSError,ValueError,subprocess.SubprocessError):print('Fleet exit event unavailable; consult appliance SSH logs.',file=sys.stderr)

def cycle(container):
    # Only explicitly removed, revoked Fleet identities may be retired.
    # Never treat an unknown or offline agent as removed.
    for path in (relay.ROOT/'assignments').iterdir():
        if not relay.ID.fullmatch(path.name):continue
        try:
            if call(container,'removed',{'agent':path.name}) is True:relay.retire_removed(path.name)
            elif call(container,'revoked',{'agent':path.name}) is True:relay.revoke(path.name)
        except (OSError,ValueError,KeyError,subprocess.SubprocessError) as e:print('Relay revocation pending:',str(e),flush=True)
    job=call(container,'next')
    if job:
        try:
            assignment,local=provision(job)
            call(container,'complete',{'agent':job['agent'],'request':job['request'],'assignment':assignment,'local_key':local})
        except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as e:
            call(container,'failure',{'agent':job['agent'],'request':job['request'],'message':'Relay setup paused: '+str(e)+'. Retry or check relay service.'})
    job=call(container,'next-test')
    if job:
        try:result=test_connection(job)
        except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):result='Diagnostic test failed; check receiver, relay and owner approval.'
        call(container,'test-result',{'agent':job['agent'],'result':result})

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--container',required=True);p.add_argument('--connect');a=p.parse_args()
    if os.geteuid()!=0:p.error('Run only as dedicated relay administrator')
    os.umask(0o077)
    if a.connect:
        try:sys.exit(connect_admin(a.container,a.connect))
        except (OSError,ValueError,subprocess.SubprocessError) as e:sys.exit(str(e))
    cycle(a.container)
