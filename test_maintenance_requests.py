import datetime as dt,os,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import fleet,enrollment,device_health,maintenance_requests as m
class Tests(unittest.TestCase):
    def test_scope_expiry_and_at_most_once(self):
        with tempfile.TemporaryDirectory() as d,patch.object(fleet,'ROOT',Path(d)):
            with fleet.connect() as db:
                agent='a'*32;t='b'*43
                report=dict(schema=1,kind='jobbi-health-share',appliance_id=agent,at=device_health.now().isoformat(),release='c'*40,free_percent=50,temperature_c=40,alerts=0,backup='verified',raid='healthy',updates='current')
                enrollment.enroll(db,enrollment.invite(db),dict(id=agent,token=t,hostname='fixture',services=['Jobbi Music'],report=report,consent=True),fleet.SERVICES)
                values=fleet.parse_record({k:[v] for k,v in dict(client='Fixture',location='Test',sold='2026-01-01',support='6',warranty='12',ssh_port='22',ssh_user='support',consent='yes').items()})
                rid=db.execute('INSERT INTO appliances(client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated) VALUES('+','.join('?' for _ in values)+')',values).lastrowid
                enrollment.attach(db,'agent-'+agent,rid)
                with self.assertRaises(ValueError):m.queue(db,rid,'restart','backend;id')
                ident=m.queue(db,rid,'restart','backend')
                q={'agent':agent,'action':'claim','id':ident,'operation':'restart','target':'backend'}
                with self.assertRaises(ValueError):m.accept(db,'z'*43,q)
                with self.assertRaises(ValueError):m.accept(db,t,{**q,'target':'dashboard'})
                self.assertEqual(m.accept(db,t,{'agent':agent,'action':'list'})['request']['id'],ident)
                self.assertEqual(m.accept(db,t,q)['request']['id'],ident)
                with self.assertRaises(ValueError):m.accept(db,t,q)
                with self.assertRaises(ValueError):m.queue(db,rid,'backup','')
                m.accept(db,t,{'agent':agent,'action':'finish','id':ident,'result':{'state':'succeeded','summary':'Completed'}})
                ident=m.queue(db,rid,'backup','')
                db.execute('UPDATE maintenance_requests SET expires=? WHERE id=?',((device_health.now()-dt.timedelta(seconds=1)).isoformat(),ident))
                self.assertIsNone(m.accept(db,t,{'agent':agent,'action':'list'})['request'])
                now=device_health.now().replace(second=0,microsecond=0)
                scheduled=(now+dt.timedelta(hours=1)).strftime('%Y-%m-%dT%H:%M')
                ident=m.queue(db,rid,'host-verify','c'*40,scheduled)
                claim={'agent':agent,'action':'claim','id':ident,'operation':'host-verify','target':'c'*40}
                self.assertIsNone(m.accept(db,t,{'agent':agent,'action':'list'})['request'])
                with self.assertRaises(ValueError):m.accept(db,t,claim)
                with patch.object(enrollment,'now',return_value=now+dt.timedelta(hours=1,minutes=1)):
                    self.assertEqual(m.accept(db,t,{'agent':agent,'action':'list'})['request']['id'],ident)
                    self.assertEqual(m.accept(db,t,claim)['request']['target'],'c'*40)
                m.accept(db,t,{'agent':agent,'action':'finish','id':ident,'result':{'state':'succeeded','summary':'Verified prior request'}})
                db.execute("UPDATE appliances SET sold=?,support=12 WHERE id=?",(device_health.now().date().isoformat(),rid))
                plan=db.execute("INSERT INTO rollout(appliance,release,status,created) VALUES(?,?,'planned',?)",
                                (rid,'e'*40,device_health.now().isoformat())).lastrowid
                with self.assertRaises(ValueError):
                    fleet.verify_rollouts(db,[plan,plan+1],None)
                self.assertIsNone(db.execute("SELECT verification FROM rollout WHERE id=?",(plan,)).fetchone()[0])
                fleet.verify_rollouts(db,[plan],None)
                self.assertEqual(m.accept(db,t,{'agent':agent,'action':'list'})['request']['target'],'e'*40)
                pending=m.accept(db,t,{'agent':agent,'action':'list'})['request']
                m.cancel(db,rid,pending['id'])
                install=db.execute("INSERT INTO rollout(appliance,release,status,created) VALUES(?,?,'planned',?)",
                                   (rid,'jobbi-home-v1.0.0',device_health.now().isoformat())).lastrowid
                fleet.request_rollouts(db,[install],None,'package-update')
                req=m.accept(db,t,{'agent':agent,'action':'list'})['request']
                self.assertEqual((req['operation'],req['target']),('package-update','jobbi-home-v1.0.0'))
                self.assertEqual(db.execute('SELECT installation FROM rollout WHERE id=?',(install,)).fetchone()[0],req['id'])
                enrollment.revoke(db,agent)
                with self.assertRaises(ValueError):m.accept(db,t,{'agent':agent,'action':'list'})

    def test_signed_host_followup_only_offers_the_reported_revision(self):
        from fleet_ui import host_followup
        import json
        rev='b'*40
        row={'operation':'host-status','state':'succeeded','target':'','result':json.dumps({'summary':'Standing approval: Host update state: rolling_back '+rev})}
        form=host_followup(row,7,'token')
        self.assertIn('host-activate',form)
        self.assertIn(rev,form)
        self.assertIn('csrf',form)
        self.assertEqual(host_followup({**row,'state':'failed'},7,'token'),'')
        self.assertEqual(host_followup({**row,'result':'{"summary":"Host update state: staged"}'},7,'token'),'')
        self.assertIn('host-verify',host_followup({**row,'operation':'host-activate','target':rev},7,'token'))
