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

    def test_bulk_updates_scope_authorization_and_history(self):
        with tempfile.TemporaryDirectory() as d,patch.object(fleet,'ROOT',Path(d)):
            with fleet.connect() as db:
                def appliance(name,agent,consent='yes',revoked=0,expired=False):
                    values=fleet.parse_record({k:[v] for k,v in dict(client=name,location='Test',sold='2020-01-01',support='6',warranty='12',ssh_port='22',ssh_user='support',consent=consent).items()})
                    rid=db.execute('INSERT INTO appliances(client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated) VALUES('+','.join('?' for _ in values)+')',values).lastrowid
                    if agent:
                        now=enrollment.now()
                        db.execute('INSERT INTO fleet_agents(id,token_hash,expires,hostname,services,appliance,revoked) VALUES(?,?,?,?,?,?,?)',
                                   (agent,enrollment.digest('b'*43),(now+dt.timedelta(days=-1 if expired else 1)).isoformat(),'fixture','',rid,revoked))
                    return rid
                one=appliance('One','a'*32)
                two=appliance('Two','c'*32)
                denied=appliance('Denied','d'*32,'')
                revoked=appliance('Revoked','e'*32,revoked=1)
                expired=appliance('Expired','f'*32,expired=True)
                missing=appliance('Missing',None)
                removed=appliance('Removed','1'*32)
                db.execute('UPDATE appliances SET removed=? WHERE id=?',(enrollment.now().isoformat(),removed))
                busy=appliance('Busy','2'*32)
                m.queue(db,busy,'backup','')
                self.assertEqual({c['id'] for c in m.update_candidates(db) if c['eligible']},{one,two})
                for ids in ([],[one,one],[one,removed],[one,999]):
                    with self.assertRaises(ValueError):m.bulk_update(db,'selected',ids)
                self.assertEqual(len(m.update_history(db)),0)
                self.assertEqual(m.bulk_update(db,'selected',[one,denied]),(1,1))
                self.assertEqual(m.bulk_update(db,'all',[]),(1,6))
                self.assertEqual(m.bulk_update(db,'all',[]),(0,7))
                jobs=m.update_history(db)
                self.assertEqual({j['appliance'] for j in jobs},{one,two})
                self.assertTrue(all((j['operation'],j['target'],j['display_state'])==('vendor-update','all','pending') for j in jobs))
                request=m.accept(db,'b'*43,{'agent':'a'*32,'action':'list'})['request']
                m.accept(db,'b'*43,{'agent':'a'*32,'action':'claim',**{k:request[k] for k in ('id','operation','target')}})
                self.assertEqual(m.bulk_update(db,'selected',[one]),(0,1))
                m.accept(db,'b'*43,{'agent':'a'*32,'action':'finish','id':request['id'],'result':{'state':'succeeded','summary':'Completed'}})
                self.assertIn('succeeded',{j['display_state'] for j in m.update_history(db)})
                db.execute('UPDATE maintenance_requests SET expires=? WHERE agent=?',((enrollment.now()-dt.timedelta(minutes=1)).isoformat(),'c'*32))
                self.assertIn('expired',{j['display_state'] for j in m.update_history(db)})
                self.assertEqual(m.bulk_update(db,'selected',[two]),(1,0))
                markup=fleet.page(db,'overview',{'updates':'1'})
                self.assertIn('Update selected',markup)
                self.assertNotIn('href="/?view=rollouts"',markup)
                self.assertNotIn('class="inventory-panel"',markup)
                self.assertNotIn('Appliance updates</strong>',markup)
                self.assertEqual(markup.count('<h2>Appliances</h2>'),1)
                for rid in (one,two,denied,revoked,expired,missing,busy):
                    self.assertEqual(markup.count(f'data-appliance="{rid}"'),1)
                    self.assertEqual(markup.count(f'/?view=device&amp;id={rid}"'),1)
                    self.assertEqual(markup.count(f'/?view=edit&amp;id={rid}"'),1)
                self.assertNotIn(f'data-appliance="{removed}"',markup)
                self.assertIn('Appliance details',markup)
                self.assertIn('Installed services',markup)
                self.assertIn('Customer inventory',fleet.page(db,'appliances'))
