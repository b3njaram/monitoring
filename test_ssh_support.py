import datetime as dt, os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import fleet,enrollment,device_health,ssh_support as m
class Tests(unittest.TestCase):
    def test_device_scope_consent_expiry_and_close(self):
        with tempfile.TemporaryDirectory() as d,patch.object(fleet,'ROOT',Path(d)),patch.dict(os.environ,{'JOBBI_SSH_RELAY_HOST':'relay.example.com','JOBBI_SSH_JUMP_USER':'tech','JOBBI_SSH_RELAY_PORT':'22'}):
            with fleet.connect() as db:
                agent='a'*32;t='b'*43
                report=dict(schema=1,kind='jobbi-health-share',appliance_id=agent,at=device_health.now().isoformat(),release='c'*40,free_percent=50,temperature_c=40,alerts=0,backup='verified',raid='healthy',updates='current')
                enrollment.enroll(db,enrollment.invite(db),dict(id=agent,token=t,hostname='fixture',services=['Jobbi Music'],report=report,consent=True),fleet.SERVICES)
                values=fleet.parse_record({k:[v] for k,v in dict(client='Fixture',location='Test',sold='2026-01-01',support='6',warranty='12',ssh_port='22',ssh_user='support',consent='yes').items()})
                rid=db.execute('INSERT INTO appliances(client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated) VALUES('+','.join('?' for _ in values)+')',values).lastrowid
                enrollment.attach(db,'agent-'+agent,rid)
                m.assign(db,rid,23456,'support')
                data=dict(id=agent,state='active',relay='relay.example.com',relay_port=22,forward_port=23456,support_user='support',expires=(device_health.now()+dt.timedelta(minutes=30)).isoformat())
                self.assertIsNone(m.command(db,agent))
                for key,value in [('relay','other.example.com'),('forward_port',23457),('support_user','root'),('expires',(device_health.now()+dt.timedelta(days=1)).isoformat())]:
                    with self.subTest(key=key),self.assertRaises(ValueError):m.accept(db,t,{**data,key:value})
                with self.assertRaises(ValueError):m.accept(db,'x'*43,data)
                m.accept(db,t,data);cmd=m.command(db,agent)
                self.assertIn('tech@relay.example.com:22',cmd);self.assertIn('StrictHostKeyChecking=yes',cmd)
                self.assertIn('HostKeyAlias=jobbi-support-'+agent,cmd)
                with patch.dict(os.environ,{'JOBBI_SSH_RELAY_TRANSPORT':'cloudflare'}):
                    self.assertIsNone(m.command(db,agent))
                    db.execute('INSERT INTO ssh_provisioned VALUES(?,?,?,?)',(agent,'jbj_'+agent[:24],'fixture','fixture'))
                    self.assertIn('cloudflared access ssh --hostname relay.example.com',m.command(db,agent))
                    self.assertNotIn('cloudflared access ssh --hostname %h',m.command(db,agent))
                    db.execute('DELETE FROM ssh_provisioned WHERE agent=?',(agent,))
                with self.assertRaises(ValueError):m.assign(db,rid,23457,'support')
                db.execute('UPDATE appliances SET consent=0 WHERE id=?',(rid,))
                self.assertIsNone(m.command(db,agent))
                db.execute('UPDATE appliances SET consent=1 WHERE id=?',(rid,))
                m.accept(db,t,{'id':agent,'state':'closed'});self.assertIsNone(m.command(db,agent))
                m.accept(db,t,data)
                db.execute('UPDATE ssh_sessions SET expires=?',((device_health.now()-dt.timedelta(seconds=1)).isoformat(),))
                self.assertIsNone(m.command(db,agent))
                enrollment.revoke(db,agent)
                with self.assertRaises(ValueError):m.accept(db,t,data)
