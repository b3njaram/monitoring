#!/usr/bin/env python3
"""Disposable CI only: actual restricted OpenSSH forwarding and isolation."""
import os,socket,subprocess,tempfile,threading,time
from pathlib import Path
import provision_relay as relay

def run(*args,**kwargs):
    return subprocess.run(args,check=True,timeout=15,stdout=subprocess.PIPE,stderr=subprocess.PIPE,**kwargs)

def main():
    if os.geteuid()!=0 or os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('JOBBI_RELAY_DISPOSABLE')!='yes':
        raise SystemExit('Requires disposable GitHub Actions runner and explicit test flag')
    if relay.ROOT.exists() or relay.UNIT.exists():raise SystemExit('Refusing existing relay installation')
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)
        def pair(name):
            p=root/name
            run('/usr/bin/ssh-keygen','-q','-t','ed25519','-N','','-f',str(p))
            return p,p.with_suffix('.pub').read_text()
        d1,p1=pair('device1');d2,p2=pair('device2');t1,k1=pair('tech1');t2,k2=pair('tech2');_,a1=pair('appliance1');_,a2=pair('appliance2')
        tunnels=[]
        try:
            cfg=relay.init('127.0.0.1',2222,'cloudflare')
            assert cfg['transport']=='cloudflare'
            listeners=run('/usr/bin/ss','-ltn').stdout.decode()
            assert '127.0.0.1:2222' in listeners and '0.0.0.0:2222' not in listeners
            known=root/'known_hosts';known.write_text('[127.0.0.1]:2222 '+cfg['relay_host_key']+'\n')
            def assign(agent,client,appliance,tech):
                return relay.assign({'schema':1,'agent':agent,'relay_client_key':client,'appliance_host_key':appliance},tech)
            x=assign('a'*32,p1,a1,k1);y=assign('b'*32,p2,a2,k2)
            assert x['forward_port']!=y['forward_port'] and x['transport']==y['transport']=='cloudflare'
            # Real disposable allocator: skip an unrelated Fleet reservation;
            # retire an unused assignment only after its keys/listener are gone.
            blocked=y['forward_port']+1
            z=relay.assign({'schema':1,'agent':'c'*32,'relay_client_key':p1,'appliance_host_key':a1},k1,reserved={str(blocked):'f'*32})
            assert z['forward_port']!=blocked
            assert relay.retire_removed(z['agent'])
            assert not (relay.ROOT/'assignments'/z['agent']).exists()
            assert (relay.ROOT/'retired'/z['agent']).is_file()
            z2=relay.assign({'schema':1,'agent':'d'*32,'relay_client_key':p1,'appliance_host_key':a1},k1,reserved={str(blocked):'f'*32})
            assert z2['forward_port']==z['forward_port']
            assert (relay.ROOT/'assignments'/y['agent']).is_file()
            def ssh(identity,user,*options):
                return ['/usr/bin/ssh','-F','/dev/null','-o','BatchMode=yes','-o','IdentitiesOnly=yes','-o','StrictHostKeyChecking=yes','-o','UserKnownHostsFile='+str(known),'-o','ConnectTimeout=5','-o','ExitOnForwardFailure=yes','-i',str(identity),'-p','2222',*options,user+'@127.0.0.1']
            def reject(args):
                p=subprocess.run(args,input=b'',stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=12)
                assert p.returncode!=0,'Unexpected authorization'
            with socket.socket() as listener:
                listener.bind(('127.0.0.1',0));listener.listen();listener.settimeout(.25)
                target=listener.getsockname()[1];stop=threading.Event()
                def serve():
                    while not stop.is_set():
                        try:c,_=listener.accept()
                        except (TimeoutError,OSError):continue
                        with c:
                            try:c.sendall(b'jobbi-fixture\n')
                            except OSError:pass
                worker=threading.Thread(target=serve,daemon=True);worker.start()
                try:
                    for identity,a in ((d1,x),(d2,y)):
                        p=subprocess.Popen(ssh(identity,a['relay_user'],'-N','-T','-R',f"127.0.0.1:{a['forward_port']}:127.0.0.1:{target}"),stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
                        tunnels.append(p)
                        for _ in range(30):
                            if p.poll() is not None:raise AssertionError('Tunnel failed: '+p.stderr.read().decode()[:500])
                            try:
                                with socket.create_connection(('127.0.0.1',a['forward_port']),timeout=.2):break
                            except OSError:time.sleep(.2)
                        else:raise AssertionError('Tunnel did not become available')
                    for identity,a in ((t1,x),(t2,y)):
                        result=run(*ssh(identity,a['jump_user'],'-W',f"127.0.0.1:{a['forward_port']}"),input=b'')
                        assert result.stdout==b'jobbi-fixture\n'
                    reject(ssh(t1,x['jump_user'],'-W',f"127.0.0.1:{y['forward_port']}"))
                    reject(ssh(t2,x['jump_user'],'-W',f"127.0.0.1:{x['forward_port']}"))
                    reject(ssh(d1,x['relay_user'],'-W',f"127.0.0.1:{x['forward_port']}"))
                    reject(ssh(d1,x['relay_user'],'-N','-T','-R',f"127.0.0.1:{y['forward_port']+1}:127.0.0.1:{target}"))
                    reject(ssh(t1,x['jump_user'],'id'))
                    relay.revoke(x['agent'])
                    reject(ssh(t1,x['jump_user'],'-W',f"127.0.0.1:{x['forward_port']}"))
                    reject(ssh(d1,x['relay_user'],'-N','-T','-R',f"127.0.0.1:{x['forward_port']}:127.0.0.1:{target}"))
                    result=run(*ssh(t2,y['jump_user'],'-W',f"127.0.0.1:{y['forward_port']}"),input=b'')
                    assert result.stdout==b'jobbi-fixture\n'
                finally:
                    stop.set();worker.join(timeout=2)
            print('PASS: real OpenSSH relay, distinct identities, restricted forwarding, no shell, revocation and other-device continuity')
        finally:
            for p in tunnels:
                p.terminate()
                try:p.wait(timeout=5)
                except subprocess.TimeoutExpired:p.kill();p.wait()
            subprocess.run(['/usr/bin/systemctl','stop','jobbi-relay.service'],check=False)
if __name__=='__main__':main()

