import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import fleet

class FleetTests(unittest.TestCase):
    def test_calendar_months(self):
        self.assertEqual(fleet.add_months(dt.date(2024,1,31),1),dt.date(2024,2,29))
        self.assertEqual(fleet.remaining("2024-01-31",1,dt.date(2024,2,28))[1],1)

    def test_automatic_asset_ids_are_unique_and_preserve_existing_references(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(fleet,"ROOT",Path(tmp)):
            data={k:[v] for k,v in dict(client="Customer",location="Test",sold=dt.date.today().isoformat(),support="6",warranty="12",host="",ssh_user="jobbi",ssh_port="22",serial="untrusted-manual").items()}
            with fleet.connect() as db:
                values=fleet.parse_record(data)
                first=fleet.record_asset_id(db,values)
                self.assertRegex(first[11],r"^JS-[0-9A-F]{12}$")
                self.assertNotEqual(first[11],values[11])
                cols="client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated"
                db.execute("INSERT INTO appliances("+cols+") VALUES("+",".join("?" for _ in first)+")",first)
                with patch.object(fleet.secrets,"token_hex",side_effect=[first[11][3:].lower(),"123456789abc"]):
                    self.assertEqual(fleet.record_asset_id(db,values)[11],"JS-123456789ABC")
                self.assertEqual(fleet.record_asset_id(db,values,first[11])[11],first[11])
                self.assertEqual(fleet.record_asset_id(db,values,"old-hardware-serial")[11],"old-hardware-serial")
                db.execute("INSERT INTO appliances("+cols+") VALUES("+",".join("?" for _ in values)+")",(*values[:11],"",*values[12:]))
            with fleet.connect() as db:
                ids=[r[0] for r in db.execute("SELECT serial FROM appliances ORDER BY id")]
                self.assertEqual(ids[0],first[11])
                self.assertRegex(ids[1],r"^JS-[0-9A-F]{12}$")
                self.assertNotEqual(ids[0],ids[1])
                page=fleet.page(db,"add")
                self.assertNotIn('name="serial"',page)
                self.assertEqual(page.count("<fieldset>"),4)
                self.assertIn("data-service-select-all",page)
                self.assertNotIn("view=settings",page)

    def test_registry_and_queue(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(fleet,"ROOT",Path(tmp)):
            with fleet.connect() as db:
                for consent in ("yes",""):
                    data={k:[v] for k,v in dict(client="<test>",location="Test",sold=dt.date.today().isoformat(),support="6",warranty="12",host="test.tailnet.ts.net",ssh_user="jobbi",ssh_port="22",key_alias="customer-key",consent=consent).items()}
                    values=fleet.parse_record(data)
                    db.execute("INSERT INTO appliances(client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated) VALUES("+",".join("?" for _ in values)+")",values)
                fleet.queue(db,"v1.0")
                fleet.queue(db,"v1.0")
                self.assertEqual(db.execute("SELECT COUNT(*) FROM rollout").fetchone()[0],1)
                rows=list(db.execute("SELECT * FROM appliances ORDER BY id"))
                self.assertIn("StrictHostKeyChecking=yes",fleet.ssh_command(rows[0]))
                self.assertNotIn("ssh -",fleet.ssh_command(rows[1]))
                self.assertIn("&lt;test&gt;",fleet.page(db))
                self.assertNotIn("<test>",fleet.page(db))
                data["host"]=["-oProxyCommand=bad"]
                with self.assertRaises(ValueError):fleet.parse_record(data)

if __name__=="__main__":unittest.main()

class OriginTests(unittest.TestCase):
    def test_exact_private_origin(self):
        origin="https://node.example.ts.net:8795"
        self.assertEqual(fleet.allowed_origins(origin),{"127.0.0.1:8795":"http://127.0.0.1:8795","node.example.ts.net:8795":origin})
        for invalid in ("http://node.example.ts.net:8795","https://node.example.ts.net:8795/","https://node.example.com:8795","https://node.example.ts.net:443","https://evil@node.example.ts.net:8795"):
            with self.assertRaises(ValueError):fleet.allowed_origins(invalid)

    def test_host_and_origin_binding(self):
        import http.client,threading
        from base64 import b64encode
        origin="https://node.example.ts.net:8795"
        auth=b"Basic "+b64encode(b"admin:fixture")
        with tempfile.TemporaryDirectory() as tmp,patch.object(fleet,"ROOT",Path(tmp)),patch.object(fleet,"ORIGINS",fleet.allowed_origins(origin)),patch.object(fleet,"AUTH",auth,create=True):
            server=fleet.http.server.ThreadingHTTPServer(("127.0.0.1",0),fleet.Handler)
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            def request(method,host,source=None,path=None,fields=None):
                c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                headers={"Host":host,"Authorization":auth.decode()}
                body=None
                if method=="POST":
                    headers.update({"Origin":source,"Content-Type":"application/x-www-form-urlencoded"})
                    body="csrf="+fleet.CSRF+"&"+(fields or "release=v1.0")
                try:
                    c.request(method,path or ("/queue" if method=="POST" else "/"),body,headers)
                    r=c.getresponse();r.read();return r.status
                finally:c.close()
            try:
                self.assertEqual(request("GET","node.example.ts.net:8795"),200)
                self.assertEqual(request("GET","evil.example:8795"),403)
                self.assertEqual(request("POST","node.example.ts.net:8795",origin),303)
                self.assertEqual(request("POST","node.example.ts.net:8795",fleet.ORIGIN),403)
                self.assertEqual(request("POST","127.0.0.1:8795",origin),403)
                self.assertEqual(request("GET","node.example.ts.net:8795",path="/?view=rollouts"),303)
                self.assertEqual(request("GET","node.example.ts.net:8795",path="/?view=settings"),303)
                self.assertEqual(request("POST","node.example.ts.net:8795",origin,path="/settings",fields="support=6&warranty=12"),404)
                self.assertEqual(request("POST","node.example.ts.net:8795",origin,path="/bulk-update",fields="scope=all"),303)
                self.assertEqual(request("POST","node.example.ts.net:8795",fleet.ORIGIN,path="/bulk-update",fields="scope=all"),403)
                self.assertEqual(request("POST","node.example.ts.net:8795",origin,path="/bulk-update",fields="scope=selected"),400)
                self.assertEqual(request("POST","node.example.ts.net:8795",origin,path="/bulk-update",fields="scope=selected&appliance=999"),400)

            finally:server.shutdown();server.server_close();worker.join()

class RemovalTests(unittest.TestCase):
    def test_remove_revokes_and_excludes(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(fleet,"ROOT",Path(tmp)):
            with fleet.connect() as db:
                data={k:[v] for k,v in dict(client="Remove me",location="Test",sold=dt.date.today().isoformat(),support="6",warranty="12",host="jobbi-client-test",ssh_user="jobbi",ssh_port="22",consent="yes").items()}
                values=fleet.parse_record(data)
                db.execute("INSERT INTO appliances(client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated) VALUES("+",".join("?" for _ in values)+")",values)
                fleet.device_health.issue(db,1)
                fleet.queue(db,"v1")
                db.commit()
                with self.assertRaises(ValueError):fleet.remove_appliance(db,1,"no")
                fleet.remove_appliance(db,1,"REMOVE")
                self.assertEqual(db.execute("SELECT status FROM rollout").fetchone()[0],"cancelled")
                self.assertIsNone(db.execute("SELECT 1 FROM device_health").fetchone())
                self.assertNotIn("Remove me",fleet.page(db))
                fleet.queue(db,"v2")
                self.assertEqual(db.execute("SELECT count(*) FROM rollout").fetchone()[0],1)
                with self.assertRaises(ValueError):fleet.device_health.issue(db,1)


class SSHRemovalTests(unittest.TestCase):
    def setUp(self):
        import os
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p=patch.object(fleet,'ROOT',Path(self.tmp.name));p.start();self.addCleanup(p.stop)
        p=patch.dict(os.environ,{'JOBBI_SSH_RELAY_HOST':'relay.example.com','JOBBI_SSH_JUMP_USER':'tech','JOBBI_SSH_RELAY_PORT':'22'});p.start();self.addCleanup(p.stop)

    def appliance(self,db,agent,port):
        data={k:[v] for k,v in dict(client='Customer '+agent[:1],location='Test',sold=dt.date.today().isoformat(),support='6',warranty='12',host='jobbi-'+agent[:1],ssh_user='jobbi',ssh_port='22',consent='yes').items()}
        values=fleet.parse_record(data)
        rid=db.execute("INSERT INTO appliances(client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated) VALUES("+",".join("?" for _ in values)+")",values).lastrowid
        now=fleet.enrollment.now()
        db.execute("INSERT INTO fleet_agents(id,token_hash,expires,hostname,services,appliance) VALUES(?,?,?,?,?,?)",(agent,'hash',(now+dt.timedelta(days=1)).isoformat(),'fixture','',rid))
        fleet.ssh_support.assign(db,rid,port,'support')
        db.execute("INSERT INTO ssh_provisioned VALUES(?,?,?,?)",(agent,'jump','fixture','fixture'))
        db.execute("INSERT INTO ssh_quick VALUES(?)",(agent,))
        db.execute("INSERT INTO ssh_sessions(agent,expires,received) VALUES(?,?,?)",(agent,(now+dt.timedelta(minutes=30)).isoformat(),now.isoformat()))
        for key,state in [('p','pending'),('c','claimed'),('s','succeeded')]:
            db.execute("INSERT INTO maintenance_requests(id,agent,operation,target,created,expires,state,updated) VALUES(?,?,?,?,?,?,?,?)",(agent+key,agent,'backup','',now.isoformat(),(now+dt.timedelta(minutes=30)).isoformat(),state,now.isoformat()))
        return rid

    def check_removed(self,db,agent):
        for table in ('ssh_assignments','ssh_sessions','ssh_provisioned','ssh_quick'):
            self.assertIsNone(db.execute('SELECT 1 FROM '+table+' WHERE agent=?',(agent,)).fetchone(),table)
        self.assertEqual(db.execute('SELECT revoked FROM fleet_agents WHERE id=?',(agent,)).fetchone()[0],1)
        self.assertEqual(db.execute("SELECT count(*) FROM ssh_events WHERE agent=? AND event='removed_assignment_released'",(agent,)).fetchone()[0],1)
        states={r['id'][-1]:r['state'] for r in db.execute('SELECT id,state FROM maintenance_requests WHERE agent=?',(agent,))}
        self.assertEqual(states,{'p':'cancelled','c':'unknown','s':'succeeded'})

    def test_remove_releases_port_and_retains_history(self):
        a,b='a'*32,'b'*32
        with fleet.connect() as db:
            rid=self.appliance(db,a,20000)
            second=self.appliance(db,b,20001)
            db.commit()
            with self.assertRaises(ValueError):fleet.ssh_support.release_removed_assignment(db,b)
            fleet.remove_appliance(db,rid,'REMOVE')
            self.check_removed(db,a)
            self.assertIsNotNone(db.execute('SELECT removed FROM appliances WHERE id=?',(rid,)).fetchone()[0])
            self.assertEqual(db.execute('SELECT forward_port FROM ssh_assignments WHERE agent=?',(b,)).fetchone()[0],20001)
            self.assertIsNotNone(db.execute('SELECT 1 FROM ssh_sessions WHERE agent=?',(b,)).fetchone())
            # New agent can use the released Fleet reservation.
            self.appliance(db,'d'*32,20000)

    def test_connect_repairs_old_tombstones_only_once(self):
        a,b,c='a'*32,'b'*32,'c'*32
        with fleet.connect() as db:
            rid=self.appliance(db,a,20000)
            self.appliance(db,b,20001)
            self.appliance(db,c,20002)
            db.execute('UPDATE fleet_agents SET revoked=1 WHERE id IN (?,?)',(a,c))
            db.execute('UPDATE appliances SET removed=?,consent=0 WHERE id=?',(fleet.discovery.now(),rid))
        for _ in range(2):
            with fleet.connect() as db:
                self.check_removed(db,a)
                self.assertEqual({r[0] for r in db.execute('SELECT agent FROM ssh_assignments')},{b,c})
                self.assertEqual({r[0] for r in db.execute('SELECT agent FROM ssh_quick')},{b,c})

