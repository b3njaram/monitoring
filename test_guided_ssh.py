"""Disposable Fleet/relay fixtures; no live host or keys are used."""
import base64,datetime as dt,json,os,struct,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import fleet,guided_ssh as g,guided_relay_worker as worker,provision_relay as relay

def pub(n):
    return 'ssh-ed25519 '+base64.b64encode(struct.pack('>I',11)+b'ssh-ed25519'+struct.pack('>I',32)+bytes([n])*32).decode()

class GuidedTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        p=patch.object(fleet,'ROOT',Path(self.tmp.name));p.start();self.addCleanup(p.stop)
        p=patch.dict(os.environ,{'JOBBI_SSH_RELAY_HOST':'relay.example.com','JOBBI_SSH_RELAY_PORT':'2222','JOBBI_SSH_RELAY_TRANSPORT':'cloudflare'});p.start();self.addCleanup(p.stop)
        self.agent='a'*32;self.token='t'*43
    def enroll(self,db,agent,token):
        report=dict(schema=1,kind='jobbi-health-share',appliance_id=agent,at=fleet.enrollment.now().isoformat(),release='c'*40,free_percent=50,temperature_c=40,alerts=0,backup='verified',raid='healthy',updates='current')
        fleet.enrollment.enroll(db,fleet.enrollment.invite(db),dict(id=agent,token=token,hostname='fixture-'+agent[0],services=['Jobbi Music'],report=report,consent=True),fleet.SERVICES)
        values=fleet.parse_record({k:[v] for k,v in dict(client='Fixture',location='Test',sold=dt.date.today().isoformat(),support='6',warranty='12',ssh_port='22',ssh_user='support',consent='yes').items()})
        rid=db.execute('INSERT INTO appliances(client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated) VALUES('+','.join('?' for _ in values)+')',values).lastrowid
        fleet.enrollment.attach(db,'agent-'+agent,rid)
        return rid
    def prepared(self,agent):
        return {'schema':1,'agent':agent,'relay_client_key':pub(1),'appliance_host_key':pub(2)}
    def assignment(self,agent,port=20000):
        return {**self.prepared(agent),'relay':'relay.example.com','relay_port':2222,'transport':'cloudflare','forward_port':port,'relay_user':'jbr_'+agent[:24],'jump_user':'jbj_'+agent[:24],'support_user':'jobbi-support','relay_host_key':pub(3),'technician_key':pub(4)}
    def owner(self,db,action,**data):
        return g.accept(db,self.token,{'agent':self.agent,'action':action,**data})
    def test_enrollment_owner_consent_retry_and_stale_port(self):
        with fleet.connect() as db:
            old=self.enroll(db,'b'*32,'b'*43)
            active=self.enroll(db,'c'*32,'c'*43)
            mine=self.enroll(db,self.agent,self.token)
            fleet.ssh_support.import_assignment(db,old,self.assignment('b'*32,20000))
            fleet.ssh_support.import_assignment(db,active,self.assignment('c'*32,20001))
            db.commit()
            # Emulate old removal implementation leaving its reservation.
            db.execute('UPDATE fleet_agents SET revoked=1 WHERE id=?',('b'*32,))
            db.execute('UPDATE appliances SET removed=?,consent=0 WHERE id=?',(fleet.discovery.now(),old))
        with fleet.connect() as db:
            self.assertIsNone(db.execute('SELECT 1 FROM ssh_assignments WHERE forward_port=20000').fetchone())
            self.assertEqual(db.execute('SELECT agent FROM ssh_assignments WHERE forward_port=20001').fetchone()[0],'c'*32)
            g.queue(db,mine);req=self.owner(db,'status')['request']
            self.assertIsNone(g.next_work(db))
            with self.assertRaises(ValueError):g.ask_test(db,mine)
            with self.assertRaises(ValueError):g.accept(db,'x'*43,{'agent':self.agent,'action':'prepare','request':req,'prepared':self.prepared(self.agent)})
            self.owner(db,'prepare',request=req,prepared=self.prepared(self.agent))
            job=g.next_work(db);self.assertEqual(job['reserved'],{'20001':'c'*32})
            # First worker call provisioned but import response was interrupted.
            d=self.assignment(self.agent)
            g.complete(db,self.agent,req,d,True)
            g.complete(db,self.agent,req,d,True)
            self.assertEqual(self.owner(db,'status')['phase'],'assigned')
            self.assertIsNone(fleet.ssh_support.active(db,self.agent))
            with self.assertRaises(ValueError):g.ask_test(db,mine)
            self.owner(db,'configured',request=req);self.owner(db,'configured',request=req)
            self.assertEqual(self.owner(db,'status')['phase'],'configured')
            with self.assertRaises(ValueError):g.ask_test(db,mine)
            fleet.ssh_support.accept(db,self.token,{'id':self.agent,'state':'active','relay':'relay.example.com','relay_port':2222,'forward_port':20000,'support_user':'jobbi-support','expires':(fleet.enrollment.now()+dt.timedelta(minutes=15)).isoformat()})
            g.ask_test(db,mine);self.assertEqual(g.next_test(db)['agent'],self.agent);self.assertIsNone(g.next_test(db))
            db.commit();fleet.remove_appliance(db,mine,'REMOVE')
            self.assertTrue(g.removed(db,self.agent))
            self.assertEqual(db.execute('SELECT agent FROM ssh_assignments WHERE forward_port=20001').fetchone()[0],'c'*32)
    def test_admin_access_only_after_standing_report_and_revocation(self):
        from unittest.mock import patch
        with fleet.connect() as db:
            rid=self.enroll(db,self.agent,self.token)
            g.queue(db,rid);req=self.owner(db,'status')['request']
            self.owner(db,'prepare',request=req,prepared=self.prepared(self.agent))
            d=self.assignment(self.agent)
            g.complete(db,self.agent,req,d,True)
            self.owner(db,'configured',request=req)
            with self.assertRaises(ValueError):g.admin_connection(db,self.agent)
            page=fleet.page(db,'device',{'id':str(rid)})
            self.assertIn('No active relay connection reported',page)
            self.assertIn('Do not revoke access or repeat setup',page)
            self.assertNotIn('sudo jobbi-connect '+self.agent,page)
            self.assertIn('Direct LAN SSH (optional)',page)
            data={'id':self.agent,'state':'active','relay':'relay.example.com','relay_port':2222,'forward_port':20000,'support_user':'jobbi-support','expires':(fleet.enrollment.now()+dt.timedelta(minutes=8)).isoformat()}
            fleet.ssh_support.accept(db,self.token,data)
            with self.assertRaises(ValueError):g.admin_connection(db,self.agent)
            fleet.ssh_support.accept(db,self.token,{**data,'mode':'admin'})
            self.assertEqual(g.admin_connection(db,self.agent),d)
            page=fleet.page(db,'device',{'id':str(rid)})
            self.assertIn('sudo jobbi-connect '+self.agent,page)
            self.assertIn('Recent SSH access activity',page)
            self.assertNotIn('Set up SSH support</button>',page)
            self.assertEqual(g.admin_connection(db,self.agent,record=False),d)
            self.assertEqual(db.execute("SELECT count(*) FROM ssh_events WHERE event='admin_connection_requested'").fetchone()[0],1)
            with self.assertRaises(ValueError):g.ask_test(db,rid)
            fleet.enrollment.revoke(db,self.agent)
            with self.assertRaises(ValueError):g.admin_connection(db,self.agent)

    def test_standing_enrollment_renews_only_while_authorized(self):
        with fleet.connect() as db:
            rid=self.enroll(db,self.agent,self.token)
            g.queue(db,rid);req=self.owner(db,'status')['request']
            self.owner(db,'prepare',request=req,prepared=self.prepared(self.agent))
            g.complete(db,self.agent,req,self.assignment(self.agent),True)
            self.owner(db,'configured',request=req)
            soon=(fleet.enrollment.now()+dt.timedelta(days=1)).isoformat()
            db.execute('UPDATE fleet_agents SET expires=? WHERE id=?',(soon,self.agent))
            data={'id':self.agent,'state':'active','relay':'relay.example.com','relay_port':2222,'forward_port':20000,'support_user':'jobbi-support','expires':(fleet.enrollment.now()+dt.timedelta(minutes=8)).isoformat()}
            fleet.ssh_support.accept(db,self.token,data)
            self.assertEqual(db.execute('SELECT expires FROM fleet_agents WHERE id=?',(self.agent,)).fetchone()[0],soon)
            fleet.ssh_support.accept(db,self.token,{**data,'mode':'admin'})
            self.assertGreater(dt.datetime.fromisoformat(db.execute('SELECT expires FROM fleet_agents WHERE id=?',(self.agent,)).fetchone()[0]),fleet.enrollment.now()+dt.timedelta(days=360))
            fleet.enrollment.revoke(db,self.agent)
            with self.assertRaises(ValueError):fleet.ssh_support.accept(db,self.token,{**data,'mode':'admin'})

    def test_admin_cli_pins_host_and_requests_root_only_after_check(self):
        from types import SimpleNamespace
        d=self.assignment(self.agent)
        with tempfile.TemporaryDirectory() as tmp,patch.object(relay,'ROOT',Path(tmp)),patch.object(worker.sys.stdin,'isatty',return_value=True),patch.object(worker.sys.stdout,'isatty',return_value=True),patch.object(worker,'call',side_effect=[d,d,True]) as call,patch.object(relay,'read_json',return_value=d),patch.object(worker,'technician',return_value=(Path(tmp)/'key',pub(4))),patch.object(worker.subprocess,'run',return_value=SimpleNamespace(returncode=0)) as run:
            private=Path(tmp)/'guided-technicians'/self.agent/'id_ed25519'
            private.parent.mkdir(parents=True);private.touch()
            self.assertEqual(worker.connect_admin('fleet',self.agent),0)
            args=run.call_args.args[0]
            self.assertIn('StrictHostKeyChecking=yes',args)
            self.assertIn('HostKeyAlias=jobbi-support-'+self.agent,args)
            self.assertEqual(args[-1],'sudo -n -i')
            self.assertEqual(call.call_args.args[1],'admin-exit')
            self.assertEqual(call.call_args.args[2]['result'],'completed')

    def test_denial_never_provisions_or_tests(self):
        with fleet.connect() as db:
            rid=self.enroll(db,self.agent,self.token)
            g.queue(db,rid);req=self.owner(db,'status')['request']
            self.owner(db,'deny',request=req)
            self.assertIsNone(g.next_work(db))
            with self.assertRaises(ValueError):self.owner(db,'configured',request=req)
            with self.assertRaises(ValueError):g.ask_test(db,rid)
            self.assertIsNone(fleet.ssh_support.active(db,self.agent))
    def test_relay_worker_reuses_exact_assignment(self):
        p=self.prepared(self.agent);d=self.assignment(self.agent)
        with tempfile.TemporaryDirectory() as tmp,patch.object(relay,'ROOT',Path(tmp)),patch.object(worker,'technician',return_value=(Path(tmp)/'key',pub(4))),patch.object(relay,'assign',return_value=d) as assign:
            (Path(tmp)/'assignments').mkdir()
            job={'agent':self.agent,'request':'f'*32,'prepared':p,'reserved':{'20001':'c'*32}}
            self.assertEqual(worker.provision(job),(d,True))
            self.assertEqual(assign.call_args.kwargs,{'resume':True,'reserved':{'20001':'c'*32}})
            # Once persisted, same assignment/key is reused. Existing manual
            # private keys are not generated or transferred by this worker.
            (Path(tmp)/'assignments'/self.agent).write_text(json.dumps(d))
            with patch.object(relay,'read_json',return_value=d):
                self.assertEqual(worker.provision(job),(d,False))

if __name__=='__main__':unittest.main()

class RelayRetirementTests(unittest.TestCase):
    def test_port_retained_until_idle_and_active_record_untouched(self):
        a,b='a'*32,'b'*32
        with tempfile.TemporaryDirectory() as tmp,patch.object(relay,'ROOT',Path(tmp)),patch.object(relay,'revoke') as revoke,patch.object(relay,'directory',side_effect=lambda path,mode:path.mkdir(exist_ok=True)),patch.object(relay.pwd,'getpwnam',return_value=type('U',(),{'pw_uid':12345})()),patch.object(relay.subprocess,'run') as proc:
            root=Path(tmp);(root/'assignments').mkdir()
            # Choose a fixture-only dynamically allocated local port in range.
            port=relay.allocate(set())
            d={'agent':a,'relay_user':'jbr_'+a[:24],'jump_user':'jbj_'+a[:24],'forward_port':port}
            (root/'assignments'/a).write_text(json.dumps(d));(root/'assignments'/b).write_text('untouched')
            with patch.object(relay,'read_json',return_value=d):
                proc.return_value.returncode=0
                with self.assertRaises(ValueError):relay.retire_removed(a)
                self.assertTrue((root/'assignments'/a).is_file())
                proc.return_value.returncode=1
                self.assertTrue(relay.retire_removed(a))
                self.assertFalse((root/'assignments'/a).exists())
                self.assertTrue((root/'retired'/a).is_file())
                self.assertEqual((root/'assignments'/b).read_text(),'untouched')
                self.assertEqual(revoke.call_count,2)
