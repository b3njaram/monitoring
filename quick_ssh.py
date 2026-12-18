#!/usr/bin/env python3
"""Enroll an already-authorized JobbiSoft appliance from a trusted technician terminal.

Uses existing SSH access to both hosts, strict host-key verification and local
sudo prompts. No new public API, no stored passwords, no private-key transfers.
"""
import argparse,base64,json,os,re,shlex,shutil,stat,subprocess,sys
from pathlib import Path
from provision_relay import key,validate_prepare,ID,host_port

BEGIN='JOBBI_PUBLIC_RESULT_BEGIN'
END='JOBBI_PUBLIC_RESULT_END'


def target(value):
    if not re.fullmatch(r'[a-zA-Z0-9_.-]+(?:@[a-zA-Z0-9][a-zA-Z0-9_.-]*)?',value) or value.startswith('-'):
        raise ValueError('Use a trusted SSH host alias or user@host')
    return value


def command(*args):
    return shlex.join([str(x) for x in args])


def public_file(name,data):
    # The only inputs transmitted in the command are public keys/assignments.
    payload=base64.b64encode(data.encode()).decode()
    return f'printf %s {shlex.quote(payload)} | base64 -d > "$work/{name}" || exit 1; '


def remote(host,cmd,files=None):
    # A forced PTY permits the normal sudo prompt. Capture only the delimited
    # public stdout result, never expect or store a password. Stderr stays live.
    setup='umask 077; work=$(mktemp -d) || exit 1; trap \'rm -rf -- "$work"\' EXIT; '
    setup+=''.join(public_file(n,v) for n,v in (files or {}).items())
    wrapped=setup+f'({cmd}) > "$work/result"; rc=$?; printf "\\n{BEGIN}\\n"; cat "$work/result"; printf "\\n{END} %s\\n" "$rc"; exit "$rc"'
    args=['ssh','-tt','-o','StrictHostKeyChecking=yes','-o','ForwardAgent=no','-o','ClearAllForwardings=yes','--',target(host),command('/bin/sh','-c',wrapped)]
    proc=subprocess.Popen(args,stdout=subprocess.PIPE)
    captured=bytearray()
    try:
        while True:
            block=os.read(proc.stdout.fileno(),4096)
            if not block:break
            sys.stderr.buffer.write(block);sys.stderr.buffer.flush()
            captured.extend(block)
            if len(captured)>262144:
                raise ValueError('Unexpected remote output')
        rc=proc.wait()
    finally:
        if proc.poll() is None:proc.kill();proc.wait()
        proc.stdout.close()
    if rc:raise ValueError('SSH or server command failed; review the displayed error')
    lines=captured.decode('utf-8',errors='replace').splitlines()
    matches=[i for i,line in enumerate(lines) if line.strip()==BEGIN]
    if len(matches)!=1:raise ValueError('Missing trusted command result')
    end=[i for i,line in enumerate(lines) if line.strip()==END+' 0' and i>matches[0]]
    if len(end)!=1:raise ValueError('Incomplete command result')
    return json.loads('\n'.join(lines[matches[0]+1:end[0]]))


def state_dir(agent):
    if not ID.fullmatch(agent):raise ValueError('Invalid agent')
    home=Path.home()/'.ssh'
    base=home/'jobbi-support'
    p=base/agent
    for folder in (home,base,p):
        folder.mkdir(mode=0o700,exist_ok=True)
        st=folder.lstat()
        if not stat.S_ISDIR(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o022:
            raise ValueError('Unsafe local SSH directory')
    return p


def ensure_key(path):
    if not path.exists():
        subprocess.run(['ssh-keygen','-q','-t','ed25519','-f',str(path)],check=True)
    st=path.lstat()
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077:
        raise ValueError('Unsafe technician private key')
    # Derive the public key rather than relying on a potentially stale .pub file.
    return key(subprocess.check_output(['ssh-keygen','-y','-f',str(path)],text=True))


def validate_assignment(d,prepared,tech,settings):
    required={'schema','agent','relay','relay_port','forward_port','relay_user','jump_user','support_user','relay_host_key','relay_client_key','appliance_host_key','technician_key'}
    if not isinstance(d,dict) or set(d) not in (required,required|{'transport'}):
        raise ValueError('Invalid assignment')
    for name in ('schema','agent','relay_client_key','appliance_host_key'):
        if d[name]!=prepared[name]:raise ValueError('Relay returned a different appliance')
    agent=d['agent']
    if d['relay_user']!='jbr_'+agent[:24] or d['jump_user']!='jbj_'+agent[:24] or d['support_user']!='jobbi-support' or key(d['technician_key'])!=tech:
        raise ValueError('Relay returned a different identity')
    host_port(d['relay'],d['relay_port'])
    if (d['relay'],d['relay_port'],d.get('transport','direct'))!=(settings['relay'],settings['relay_port'],settings['transport']):
        raise ValueError('Relay and Fleet configuration do not match')
    if type(d['forward_port']) is not int or not 20000<=d['forward_port']<=59999:raise ValueError('Invalid listener')
    key(d['relay_host_key'])
    return d


def install_local(folder,d,private):
    relay=d['relay'];port=d['relay_port'];agent=d['agent']
    # Relay is verified via the already-pinned normal administrative SSH
    # connection; the appliance key via the already-pinned LAN connection.
    host=relay if port==22 else f'[{relay}]:{port}'
    known=folder/'known_hosts'
    cfg=folder/'config'
    # OpenSSH runs ProxyCommand via a shell; quote literal trusted path.
    if any(ch in str(x) for x in (folder,private) for ch in '\r\n%"\\'):
        raise ValueError('Unsupported local SSH path')
    # A dedicated config for both endpoints; no global known_hosts edits.
    relay_alias='jobbi-relay-'+agent
    device_alias='jobbi-'+agent
    proxy='ProxyCommand cloudflared access ssh --hostname '+relay+'\n' if d.get('transport')=='cloudflare' else ''
    text=f'''Host {relay_alias}
    HostName {relay}
    Port {port}
    User {d['jump_user']}
    {proxy.rstrip()}
    IdentityFile "{private}"
    IdentitiesOnly yes
    UserKnownHostsFile "{known}"
    GlobalKnownHostsFile /dev/null
    StrictHostKeyChecking yes
    ForwardAgent no
Host {device_alias}
    HostName 127.0.0.1
    Port {d['forward_port']}
    User {d['support_user']}
    HostKeyAlias jobbi-support-{agent}
    ProxyCommand ssh -F {shlex.quote(str(cfg))} -W %h:%p {relay_alias}
    IdentityFile "{private}"
    IdentitiesOnly yes
    UserKnownHostsFile "{known}"
    GlobalKnownHostsFile /dev/null
    StrictHostKeyChecking yes
    ForwardAgent no
'''
    for p,data in ((known,host+' '+key(d['relay_host_key'])+'\njobbi-support-'+agent+' '+key(d['appliance_host_key'])+'\n'),(cfg,text)):
        if p.exists():
            st=p.lstat()
            if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or p.read_text()!=data:raise ValueError('Local SSH configuration differs; review before replacing')
        else:
            fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
            with os.fdopen(fd,'w') as f:f.write(data)
    return command('ssh','-F',cfg,device_alias)


def enroll(a):
    if not sys.stdin.isatty():raise ValueError('Run from an interactive trusted technician terminal')
    instance=a.instance
    if not instance.startswith('/') or '\n' in instance:raise ValueError('Use the absolute installed instance path')
    if input('Owner authorized SSH setup on this exact appliance? Type YES: ')!='YES':
        raise ValueError('Canceled by operator')
    prepare=command('sudo','python3','/opt/jobbi-aio/scripts/provision_ssh_support.py',instance,'prepare','--confirm')
    prepared=validate_prepare(remote(a.appliance,prepare))
    agent=prepared['agent']
    folder=state_dir(agent)
    private=Path(a.technician_key).expanduser().absolute() if a.technician_key else folder/'id_ed25519'
    tech=ensure_key(private)
    fleet_cd='cd '+shlex.quote(a.fleet_dir)+' && '
    # Fleet CLI runs as the existing non-root container user, not via a web API.
    fleet_cmd=fleet_cd+'docker compose exec -T fleet python /app/fleet_ssh_cli.py '
    cfg=remote(a.relay,fleet_cmd+command('check',agent))
    if cfg.get('agent')!=agent:raise ValueError('Fleet did not confirm this appliance')
    if cfg.get('transport')=='cloudflare':
        if not shutil.which('cloudflared'):
            raise ValueError('Install the Cloudflare SSH client on this technician workstation and rerun')
        check=remote(a.appliance,"if test -x /usr/bin/cloudflared; then printf '{\"available\":true}'; else printf '{\"available\":false}'; fi")
        if check.get('available') is not True:
            raise ValueError('On the appliance, run sudo bash /opt/jobbi-aio/scripts/install-cloudflare-ssh-client.sh, then rerun')
    assignment=remote(a.relay,fleet_cd+'sudo python3 provision_relay.py assign --prepared "$work/prepared.json" --technician-key "$work/technician.pub" --confirm --resume',
                      {'prepared.json':json.dumps(prepared),'technician.pub':tech+'\n'})
    validate_assignment(assignment,prepared,tech,cfg)
    conn=install_local(folder,assignment,private)
    remote(a.relay,fleet_cmd+command('import',agent)+' < "$work/assignment.json"',{'assignment.json':json.dumps(assignment)})
    result=remote(a.appliance,command('sudo','python3','/opt/jobbi-aio/scripts/provision_ssh_support.py',instance,'apply','--assignment')+' "$work/assignment.json" --confirm',
                  {'assignment.json':json.dumps(assignment)})
    if result.get('configured') is not True or result.get('agent')!=agent:raise ValueError('Appliance did not confirm setup')
    print('\nSSH configured; standing access is NOT enabled. In Owner Tools, refresh SSH status and grant standing admin access once if the owner agrees.\nThen connect from this workstation:\n'+conn)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--appliance',required=True,type=target)
    p.add_argument('--relay',required=True,type=target)
    p.add_argument('--instance',default='/srv/jobbi-data/laptop-test')
    p.add_argument('--fleet-dir',default='monitoring',help='Fleet checkout relative to relay admin home, or absolute')
    p.add_argument('--technician-key',help='Existing dedicated local private key, if previously assigned')
    a=p.parse_args()
    try:enroll(a)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as e:
        sys.exit('Setup stopped: '+str(e)+'\nNo automatic access granted. Review partial provisioning before retrying.')


if __name__=='__main__':main()
