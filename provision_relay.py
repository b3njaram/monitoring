#!/usr/bin/env python3
"""Provision a dedicated Ubuntu SSH relay, with isolated per-appliance identities.

Run only as the administrator of a dedicated relay VPS. No changes to the
existing system SSH daemon, firewall, cloud account, or customer appliance.
"""
import argparse,base64,fcntl,grp,json,os,pwd,re,socket,stat,struct,subprocess,sys
from pathlib import Path
ROOT=Path('/etc/jobbi-relay')
UNIT=Path('/etc/systemd/system/jobbi-relay.service')
DEVICE_GROUP='jobbi-relay-devices'
TECH_GROUP='jobbi-relay-technicians'
ID=re.compile('[a-f0-9]{32}')
HOST=re.compile('[a-z0-9][a-z0-9.-]{1,250}')
def key(value):
    if not isinstance(value,str) or len(value)>256:raise ValueError('Invalid public key')
    parts=value.strip().split()
    if len(parts)<2 or parts[0]!='ssh-ed25519':raise ValueError('Use Ed25519 public keys')
    raw=base64.b64decode(parts[1],validate=True)
    prefix=struct.pack('>I',11)+b'ssh-ed25519'+struct.pack('>I',32)
    if len(raw)!=len(prefix)+32 or not raw.startswith(prefix):raise ValueError('Invalid public key')
    return 'ssh-ed25519 '+base64.b64encode(raw).decode()
def run(*args):
    subprocess.run(args,check=True,timeout=60,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
def directory(p,mode):
    p.mkdir(mode=mode,exist_ok=True)
    s=p.lstat()
    if not stat.S_ISDIR(s.st_mode) or s.st_uid!=0 or s.st_mode&0o022:raise ValueError('Unsafe relay directory')
    p.chmod(mode)
def write(p,value,mode=0o600):
    fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,mode)
    with os.fdopen(fd,'w') as out:
        os.fchmod(out.fileno(),mode);out.write(value);out.flush();os.fsync(out.fileno())
def read_json(p,root_owned=False):
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as inp:
        s=os.fstat(inp.fileno())
        if not stat.S_ISREG(s.st_mode) or s.st_size>16384 or root_owned and (s.st_uid!=0 or s.st_mode&0o077):raise ValueError('Invalid relay record')
        return json.load(inp)
def host_port(host,port):
    if not isinstance(host,str) or not HOST.fullmatch(host) or '..' in host or type(port) is not int or not 1024<=port<=65535 or 20000<=port<=59999:raise ValueError('Use a dedicated relay hostname and port outside the listener allocation range')
def group(name):
    try:return grp.getgrnam(name)
    except KeyError:run('/usr/sbin/groupadd','--system',name);return grp.getgrnam(name)
def user(name,g):
    try:u=pwd.getpwnam(name)
    except KeyError:
        run('/usr/sbin/useradd','--system','--no-create-home','--home-dir','/nonexistent','--shell','/usr/sbin/nologin','--gid',g,name)
        u=pwd.getpwnam(name)
    if u.pw_uid==0 or u.pw_shell!='/usr/sbin/nologin' or u.pw_dir!='/nonexistent' or u.pw_gid!=grp.getgrnam(g).gr_gid or set(os.getgrouplist(name,u.pw_gid))!={u.pw_gid}:raise ValueError('Existing relay account differs')
def config(port,transport='direct'):
    if transport not in ('direct','cloudflare'):raise ValueError('Invalid relay transport')
    address='127.0.0.1' if transport=='cloudflare' else '0.0.0.0'
    return f"""Port {port}
ListenAddress {address}
HostKey {ROOT}/host_ed25519
PidFile /run/jobbi-relay.pid
AuthorizedKeysFile {ROOT}/keys/%u
AllowGroups {DEVICE_GROUP} {TECH_GROUP}
PermitRootLogin no
PubkeyAuthentication yes
AuthenticationMethods publickey
PasswordAuthentication no
KbdInteractiveAuthentication no
UsePAM yes
PermitTTY no
AllowTcpForwarding no
GatewayPorts no
AllowAgentForwarding no
X11Forwarding no
PermitTunnel no
PermitUserRC no
PermitUserEnvironment no
StrictModes yes
MaxAuthTries 3
MaxStartups 10:30:60
MaxSessions 0
LoginGraceTime 20
ClientAliveInterval 30
ClientAliveCountMax 2
LogLevel VERBOSE
Match Group {DEVICE_GROUP}
    AllowTcpForwarding remote
    PermitOpen none
Match Group {TECH_GROUP}
    AllowTcpForwarding local
    PermitListen none
"""
def init(host,port,transport='direct'):
    host_port(host,port)
    if transport not in ('direct','cloudflare'):raise ValueError('Invalid relay transport')
    if ROOT.exists() or ROOT.is_symlink() or UNIT.exists() or UNIT.is_symlink():raise ValueError('Existing relay setup: review rather than overwrite')
    if not Path('/usr/sbin/sshd').is_file():raise ValueError('Install Ubuntu openssh-server first')
    directory(ROOT,0o755);directory(ROOT/'keys',0o755);directory(ROOT/'assignments',0o700)
    group(DEVICE_GROUP);group(TECH_GROUP)
    run('/usr/bin/ssh-keygen','-q','-t','ed25519','-N','','-f',str(ROOT/'host_ed25519'))
    write(ROOT/'settings.json',json.dumps({'relay':host,'relay_port':port,**({'transport':transport} if transport=='cloudflare' else {})})+'\n')
    write(ROOT/'sshd_config',config(port,transport),0o644)
    directory(Path('/run/sshd'),0o755)
    run('/usr/sbin/sshd','-t','-f',str(ROOT/'sshd_config'))
    write(UNIT,f"""[Unit]
Description=Dedicated JobbiSoft support relay
After=network.target
[Service]
Type=simple
ExecStartPre=/usr/bin/install -d -m 0755 /run/sshd
ExecStart=/usr/sbin/sshd -D -e -f {ROOT}/sshd_config
Restart=on-failure
[Install]
WantedBy=multi-user.target
""",0o644)
    run('/usr/bin/systemctl','daemon-reload');run('/usr/bin/systemctl','enable','--now',UNIT.name)
    run('/usr/bin/systemctl','is-active','--quiet',UNIT.name)
    return {'relay':host,'relay_port':port,'transport':transport,'relay_host_key':key((ROOT/'host_ed25519.pub').read_text())}
def validate_prepare(d):
    if not isinstance(d,dict) or set(d)!={'schema','agent','relay_client_key','appliance_host_key'} or d['schema']!=1 or not isinstance(d['agent'],str) or not ID.fullmatch(d['agent']):raise ValueError('Invalid appliance request')
    return {**d,'relay_client_key':key(d['relay_client_key']),'appliance_host_key':key(d['appliance_host_key'])}
def device_key(public,port):
    return 'restrict,port-forwarding,permitlisten="127.0.0.1:'+str(port)+'" '+key(public)+'\n'
def tech_key(public,port):
    return 'restrict,port-forwarding,permitopen="127.0.0.1:'+str(port)+'" '+key(public)+'\n'
def allocate(used):
    for port in range(20000,60000):
        if port in used:continue
        with socket.socket() as s:
            try:s.bind(('127.0.0.1',port))
            except OSError:continue
            return port
    raise ValueError('No free relay listener')
def assign(prepared,technician,resume=False,reserved=None):
    d=validate_prepare(prepared);technician=key(technician)
    cfg=read_json(ROOT/'settings.json',True);host_port(cfg['relay'],cfg['relay_port'])
    if cfg.get('transport','direct') not in ('direct','cloudflare'):raise ValueError('Invalid relay transport')
    ident=d['agent'];path=ROOT/'assignments'/ident
    with (ROOT/'assign.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        retired=ROOT/'retired'/ident
        if retired.exists() or retired.is_symlink():raise ValueError('Retired relay identity cannot be reused')
        reserved=reserved or {}
        if path.exists() or path.is_symlink():
            if not resume:raise ValueError('Existing assignment: review before changing')
            old=read_json(path,True)
            if any(old.get(k)!=v for k,v in {**d,**cfg,'technician_key':technician}.items()):
                raise ValueError('Existing assignment differs; no keys changed')
            port=old['forward_port']
            if str(port) in reserved and reserved[str(port)]!=ident:raise ValueError('Relay port belongs to another active Fleet appliance')
            device='jbr_'+ident[:24];jump='jbj_'+ident[:24]
            if old.get('relay_user')!=device or old.get('jump_user')!=jump or type(port) is not int or not 20000<=port<=59999:
                raise ValueError('Existing assignment invalid')
            for name,expected in ((device,device_key(d['relay_client_key'],port)),(jump,tech_key(technician,port))):
                f=ROOT/'keys'/name
                st=f.lstat()
                if not stat.S_ISREG(st.st_mode) or st.st_uid!=0 or st.st_mode&0o022 or f.read_text()!=expected:
                    raise ValueError('Existing relay keys differ or were revoked')
            if old.get('relay_host_key')!=key((ROOT/'host_ed25519.pub').read_text()):
                raise ValueError('Relay host key changed')
            return old
        records=[read_json(p,True) for p in (ROOT/'assignments').iterdir() if ID.fullmatch(p.name)]
        used={r['forward_port'] for r in records}|{int(p) for p,a in reserved.items() if a!=ident}
        port=allocate(used)
        device='jbr_'+ident[:24];jump='jbj_'+ident[:24]
        if any(r['relay_user']==device or r['jump_user']==jump for r in records):raise ValueError('Account identity collision')
        user(device,DEVICE_GROUP);user(jump,TECH_GROUP)
        result={**d,**cfg,'forward_port':port,'relay_user':device,'jump_user':jump,'support_user':'jobbi-support','relay_host_key':key((ROOT/'host_ed25519.pub').read_text()),'technician_key':technician}
        # Reserve the assignment first. A partial failure is fail-closed and
        # retains its port; do not automatically reassign it to another device.
        write(path,json.dumps(result)+'\n')
        write(ROOT/'keys'/device,device_key(d['relay_client_key'],port),0o644)
        try:write(ROOT/'keys'/jump,tech_key(technician,port),0o644)
        except BaseException:
            (ROOT/'keys'/device).unlink(missing_ok=True);raise
        return result
def revoke(agent):
    if not isinstance(agent,str) or not ID.fullmatch(agent):raise ValueError('Invalid device')
    d=read_json(ROOT/'assignments'/agent,True)
    if d['agent']!=agent or d['relay_user']!='jbr_'+agent[:24] or d['jump_user']!='jbj_'+agent[:24]:raise ValueError('Invalid assignment identity')
    for name,g in ((d['relay_user'],DEVICE_GROUP),(d['jump_user'],TECH_GROUP)):
        u=pwd.getpwnam(name)
        if u.pw_uid==0 or u.pw_gid!=grp.getgrnam(g).gr_gid:raise ValueError('Unexpected relay account')
        (ROOT/'keys'/name).unlink(missing_ok=True)
        # Only dedicated account processes, not other customers or the SSH server.
        subprocess.run(['/usr/bin/pkill','-TERM','-u',str(u.pw_uid)],check=False,timeout=10,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    return {'revoked':True,'agent':agent}
def retire_removed(agent):
    """Caller must have verified the Fleet tombstone. Retain reservation on any failure."""
    if not isinstance(agent,str) or not ID.fullmatch(agent):raise ValueError('Invalid relay agent')
    with (ROOT/'assign.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        path=ROOT/'assignments'/agent
        if not path.exists():return False
        d=read_json(path,True)
        revoke(agent)
        # Key removal and termination precede reuse. Do not reuse a listener
        # while either dedicated account has processes or the port is bound.
        for name in (d['relay_user'],d['jump_user']):
            uid=pwd.getpwnam(name).pw_uid
            p=subprocess.run(['/usr/bin/pgrep','-u',str(uid)],check=False,timeout=10,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            if p.returncode!=1:raise ValueError('Relay sessions still draining; reservation retained')
        with socket.socket() as sock:
            try:sock.bind(('127.0.0.1',d['forward_port']))
            except OSError:raise ValueError('Relay listener still occupied; reservation retained') from None
        directory(ROOT/'retired',0o700)
        dest=ROOT/'retired'/agent
        if dest.exists() or dest.is_symlink():raise ValueError('Retired identity already recorded')
        path.rename(dest)
        return True

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('action',choices=['init','assign','revoke']);p.add_argument('--host');p.add_argument('--port',type=int,default=2222);p.add_argument('--transport',choices=['direct','cloudflare'],default='direct');p.add_argument('--prepared',type=Path);p.add_argument('--technician-key',type=Path);p.add_argument('--agent');p.add_argument('--confirm',action='store_true');p.add_argument('--resume',action='store_true');a=p.parse_args()
    if os.geteuid()!=0 or not a.confirm:p.error('Dedicated relay administrator and explicit --confirm required')
    os.umask(0o077)
    if a.action=='init' and a.host:result=init(a.host,a.port,a.transport)
    elif a.action=='assign' and a.prepared and a.technician_key:result=assign(read_json(a.prepared),a.technician_key.read_text(),a.resume)
    elif a.action=='revoke' and a.agent:result=revoke(a.agent)
    else:p.error('Missing action arguments')
    print(json.dumps(result,indent=2))
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):sys.exit('Relay provisioning stopped; review local service and assignment records.')

