import datetime as dt,json,os,struct,tempfile,unittest,base64
from pathlib import Path
from unittest.mock import patch
import fleet,enrollment,device_health,fleet_ssh_cli,quick_ssh as q

def public(byte):
    return 'ssh-ed25519 '+base64.b64encode(struct.pack('>I',11)+b'ssh-ed25519'+struct.pack('>I',32)+byte*32).decode()

class QuickSSHTests(unittest.TestCase):
    def fixture(self):
        a='a'*32
        prepared={'schema':1,'agent':a,'relay_client_key':public(b'c'),'appliance_host_key':public(b'a')}
        tech=public(b't')
        cfg={'relay':'relay.example.com','relay_port':2222,'transport':'cloudflare'}
        assigned={**prepared,**cfg,'forward_port':20001,'relay_user':'jbr_'+a[:24],'jump_user':'jbj_'+a[:24],'support_user':'jobbi-support','relay_host_key':public(b'r'),'technician_key':tech}
        return a,prepared,tech,cfg,assigned

    def test_validate_assignment_and_pin_local_keys(self):
        a,p,t,c,d=self.fixture()
        self.assertEqual(q.validate_assignment(d,p,t,c),d)
        for name,value in [('agent','b'*32),('relay','bad.example.com'),('technician_key',public(b'x')),('forward_port',22),('support_user','root')]:
            with self.subTest(name=name),self.assertRaises(ValueError):
                q.validate_assignment({**d,name:value},p,t,c)
        with tempfile.TemporaryDirectory() as path:
            folder=Path(path)
            cmd=q.install_local(folder,d,folder/'id_ed25519')
            self.assertIn('jobbi-'+a,cmd)
            self.assertIn('StrictHostKeyChecking yes',(folder/'config').read_text())
            self.assertIn('cloudflared access ssh --hostname relay.example.com',(folder/'config').read_text())
            self.assertIn('jobbi-support-'+a+' '+p['appliance_host_key'],(folder/'known_hosts').read_text())
            self.assertEqual((folder/'known_hosts').stat().st_mode&0o777,0o600)
            self.assertEqual(q.install_local(folder,d,folder/'id_ed25519'),cmd)
            with self.assertRaises(ValueError):q.install_local(folder,{**d,'relay_host_key':public(b'x')},folder/'id_ed25519')

    def test_fleet_import_scoped_and_consent_required(self):
        a,p,t,c,d=self.fixture()
        with tempfile.TemporaryDirectory() as path,patch.object(fleet,'ROOT',Path(path)),patch.dict(os.environ,{'JOBBI_SSH_RELAY_HOST':c['relay'],'JOBBI_SSH_RELAY_PORT':str(c['relay_port']),'JOBBI_SSH_RELAY_TRANSPORT':'cloudflare'}):
            with self.assertRaises(ValueError):fleet_ssh_cli.apply(a)
            with fleet.connect() as db:
                report=dict(schema=1,kind='jobbi-health-share',appliance_id=a,at=device_health.now().isoformat(),release='c'*40,free_percent=50,temperature_c=40,alerts=0,backup='verified',raid='healthy',updates='current')
                enrollment.enroll(db,enrollment.invite(db),dict(id=a,token='b'*43,hostname='fixture',services=['Jobbi Music'],report=report,consent=True),fleet.SERVICES)
                values=fleet.parse_record({k:[v] for k,v in dict(client='Fixture',location='Test',sold='2026-01-01',support='6',warranty='12',ssh_port='22',ssh_user='support',consent='yes').items()})
                rid=db.execute('INSERT INTO appliances(client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated) VALUES('+','.join('?' for _ in values)+')',values).lastrowid
                enrollment.attach(db,'agent-'+a,rid)
            self.assertEqual(fleet_ssh_cli.apply(a)['relay'],c['relay'])
            with self.assertRaises(ValueError):fleet_ssh_cli.apply(a,{**d,'agent':'b'*32})
            self.assertTrue(fleet_ssh_cli.apply(a,d)['imported'])
            with fleet.connect() as db:
                self.assertEqual(db.execute('SELECT agent FROM ssh_quick').fetchone()[0],a)
                self.assertIsNone(fleet.ssh_support.active(db,a))
                db.execute('UPDATE appliances SET consent=0 WHERE id=?',(rid,))
            with self.assertRaises(ValueError):fleet_ssh_cli.apply(a,d)

    def test_public_exchange_without_manual_files(self):
        # Exercise the actual shell wrapper and JSON framing against an SSH
        # transport stub. No remote machine or real credentials are used.
        with tempfile.TemporaryDirectory() as path:
            f=Path(path)/'ssh'
            f.write_text('#!/bin/sh\nfor last do :; done\nexec /bin/sh -c "$last"\n')
            f.chmod(0o700)
            with patch.dict(os.environ,{'PATH':path+':'+os.environ['PATH']}):
                result=q.remote('fixture', 'cat "$work/assignment.json"', {'assignment.json':json.dumps({'public':'fixture'})})
                self.assertEqual(result,{'public':'fixture'})
                with self.assertRaises(ValueError):q.remote('fixture','exit 4')

    def test_ssh_alias_validation(self):
        for v in ('-oProxyCommand=bad','user@host;echo bad','user@host/path','user@-host',''):
            with self.assertRaises(ValueError):q.target(v)
        self.assertEqual(q.target('owner@192.168.1.214'),'owner@192.168.1.214')

if __name__=='__main__':unittest.main()
