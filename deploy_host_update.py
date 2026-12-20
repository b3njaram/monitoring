#!/usr/bin/env python3
"""Deliver a signed JobbiSoft management release over an authorized pinned relay."""
import argparse,hashlib,json,os,re,stat,subprocess,tempfile
from pathlib import Path
from provision_relay import key

FILES=('host-update.json','host-update.sig','host-update.bundle')
LIMITS=(8192,16384,100*1024*1024)
SHA=re.compile('[a-f0-9]{40}')
DIGEST=re.compile('[a-f0-9]{64}')
AGENT=re.compile('[a-f0-9]{32}')
HOST=re.compile('[a-z0-9][a-z0-9.-]{1,250}')
TEMP=re.compile('/tmp/jobbi-host-update[.][A-Za-z0-9]{10}')

def run(*args,**kwargs):
    return subprocess.run(args,check=True,timeout=240,**kwargs)

def assignment(d):
    expected={'schema','agent','relay','relay_port','forward_port','relay_user','jump_user','support_user','relay_host_key','relay_client_key','appliance_host_key','technician_key','transport'}
    if not isinstance(d,dict) or set(d)!=expected or d['schema']!=1 or d['transport']!='cloudflare':raise ValueError('Verified Cloudflare assignment required')
    a=d['agent'];h=d['relay']
    if not isinstance(a,str) or not AGENT.fullmatch(a) or not isinstance(h,str) or not HOST.fullmatch(h) or '..' in h:raise ValueError('Invalid assignment identity')
    if d['relay_user']!='jbr_'+a[:24] or d['jump_user']!='jbj_'+a[:24] or d['support_user']!='jobbi-support':raise ValueError('Unexpected assignment accounts')
    if type(d['relay_port']) is not int or not 1024<=d['relay_port']<=65535 or type(d['forward_port']) is not int or not 20000<=d['forward_port']<=59999:raise ValueError('Invalid relay ports')
    for k in ('relay_host_key','relay_client_key','appliance_host_key','technician_key'):key(d[k])
    return d

def copy_package(source,dest,public):
    # Make a private snapshot before signature verification and upload.
    for filename,limit in zip(FILES,LIMITS):
        fd=os.open(source/filename,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,'rb') as inp,(dest/filename).open('xb') as out:
            s=os.fstat(inp.fileno())
            if not stat.S_ISREG(s.st_mode) or not 0<s.st_size<=limit:raise ValueError('Invalid package file')
            total=0
            while chunk:=inp.read(65536):
                total+=len(chunk)
                if total>limit:raise ValueError('Oversized package file')
                out.write(chunk)
    m=json.loads((dest/FILES[0]).read_text())
    if set(m)!={'schema','sequence','base','target','bundle_sha256'} or type(m['schema']) is not int or m['schema']!=1 or type(m['sequence']) is not int or not 1<=m['sequence']<=2147483647:raise ValueError('Invalid manifest')
    if not all(isinstance(m[k],str) and SHA.fullmatch(m[k]) for k in ('base','target')) or m['base']==m['target'] or not isinstance(m['bundle_sha256'],str) or not DIGEST.fullmatch(m['bundle_sha256']):raise ValueError('Invalid revision or digest')
    run('openssl','dgst','-sha256','-verify',str(public),'-signature',str(dest/FILES[1]),str(dest/FILES[0]))
    with (dest/FILES[2]).open('rb') as inp:
        h=hashlib.sha256()
        while chunk:=inp.read(65536):h.update(chunk)
    if h.hexdigest()!=m['bundle_sha256']:raise ValueError('Bundle digest mismatch')
    return m

def config_file(d,identity,work,local_relay=False):
    d=assignment(d)
    identity=identity.resolve(strict=True)
    s=identity.stat()
    if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.getuid() or s.st_mode&0o077:raise ValueError('Use a private technician identity file')
    # Avoid SSH configuration token expansion or shell metacharacters in paths.
    if not re.fullmatch(r'/[A-Za-z0-9_./-]+',str(identity)):raise ValueError('Use a simple absolute identity path')
    public=run('ssh-keygen','-y','-f',str(identity),stdout=subprocess.PIPE,text=True).stdout
    if key(public)!=key(d['technician_key']):raise ValueError('Technician key does not match this appliance')
    known=work/'known_hosts'
    known.write_text('['+d['relay']+']:'+str(d['relay_port'])+' '+key(d['relay_host_key'])+'\njobbi-support-'+d['agent']+' '+key(d['appliance_host_key'])+'\n')
    known.chmod(0o600)
    conf=work/'ssh_config'
    proxy = "" if local_relay else f"    ProxyCommand ssh -F {conf} -W %h:%p relay\n"
    conf.write_text(f"""Host *
    BatchMode yes
    StrictHostKeyChecking yes
    UserKnownHostsFile {known}
    GlobalKnownHostsFile /dev/null
    UpdateHostKeys no
    IdentitiesOnly yes
    IdentityFile {identity}
    ForwardAgent no
    ForwardX11 no
    ConnectTimeout 20
    ServerAliveInterval 15
    ServerAliveCountMax 2
Host relay
    HostName {d['relay']}
    Port {d['relay_port']}
    User {d['jump_user']}
    ProxyCommand cloudflared access ssh --hostname {d['relay']}
Host appliance
    HostName 127.0.0.1
    Port {d['forward_port']}
    User {d['support_user']}
    HostKeyAlias jobbi-support-{d['agent']}
{proxy}""")
    conf.chmod(0o600)
    return conf

def deliver(d,identity,public,package,activate=False,*,expected=None,progress=print,local_relay=False,guarded=False):
    with tempfile.TemporaryDirectory(prefix='jobbi-update-',dir='/tmp') as tmp:
        work=Path(tmp)
        m=copy_package(package,work,public.resolve(strict=True))
        if expected is not None and m != expected:
            raise ValueError('Package changed after review')
        progress('Signature verified. Checking relay and appliance identity.')
        conf=config_file(d,identity,work,local_relay=True) if local_relay else config_file(d,identity,work)
        ssh=['ssh','-F',str(conf),'appliance']
        # Verify that standing admin access is real, rather than a diagnostic response.
        output=run(*ssh,'sudo -n /usr/bin/id -u',stdout=subprocess.PIPE,text=True).stdout.strip()
        if output!='0':raise ValueError('Standing administrator access is not available')
        current=json.loads(run(*ssh,'sudo -n /usr/bin/python3 /usr/local/lib/jobbi/host_update.py status',
                               stdout=subprocess.PIPE,text=True).stdout)
        def exact(status,phase,installed):
            return (status.get('phase')==phase and status.get('installed')==installed
                    and status.get('target')==m['target'] and status.get('sequence')==m['sequence']
                    and status.get('previous')==m['base'])
        if exact(current,'installed',m['target']):
            progress('Exact signed revision already installed. No changes needed.')
            return
        if not exact(current,'staged',m['base']):
            if (current.get('installed') != m['base'] or current.get('phase') not in ('idle','installed','rolled_back')
                    or type(current.get('sequence')) is not int or current['sequence'] >= m['sequence']):
                raise ValueError('Current appliance revision or update sequence differs')
            progress('Installed revision verified. Uploading signed package.')
            remote=run(*ssh,'umask 077; /usr/bin/mktemp -d /tmp/jobbi-host-update.XXXXXXXXXX',stdout=subprocess.PIPE,text=True).stdout.strip()
            if not TEMP.fullmatch(remote):raise ValueError('Unexpected remote staging path')
            try:
                run('scp','-F',str(conf),*[str(work/name) for name in FILES],'appliance:'+remote+'/')
                progress('Upload complete. Appliance is verifying and staging the update.')
                run(*ssh,'sudo -n /usr/bin/python3 /usr/local/lib/jobbi/host_update.py stage '+remote+' --confirm')
                status=json.loads(run(*ssh,'sudo -n /usr/bin/python3 /usr/local/lib/jobbi/host_update.py status',
                                      stdout=subprocess.PIPE,text=True).stdout)
                if not exact(status,'staged',m['base']):
                    raise ValueError('Could not confirm the exact staged revision')
            finally:
                try:run(*ssh,'/usr/bin/rm -f '+ ' '.join(remote+'/'+name for name in FILES)+'; /usr/bin/rmdir '+remote)
                except (OSError,subprocess.SubprocessError):progress('Temporary upload cleanup pending; retry or inspect appliance /tmp.')
        else:progress('Exact signed revision already staged; resuming without upload.')
        progress('Signed target staged: '+m['target'])
        if activate:
            if guarded:
                run(*ssh,'sudo -n /usr/bin/python3 /usr/local/lib/jobbi/host_update_guard.py activate')
            else:run(*ssh,'sudo -n /usr/bin/systemctl --no-block reboot')
            progress('Reboot requested. Reconnect to verify installed revision and health.')
        else:progress('Staged. Activate during the approved maintenance window.')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('assignment','identity','signing-public-key','package'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--confirm',action='store_true')
    p.add_argument('--activate',action='store_true',help='Request reboot after signed staging')
    a=p.parse_args()
    if not a.confirm:p.error('Confirm this customer authorized standing administration and the maintenance window')
    if a.assignment.stat().st_size>16384:p.error('Assignment too large')
    deliver(assignment(json.loads(a.assignment.read_text())),a.identity,a.signing_public_key,a.package,a.activate)
if __name__=='__main__':
    try:main()
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        raise SystemExit('Delivery stopped: '+str(exc))
