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
            def request(method,host,source=None):
                c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                headers={"Host":host,"Authorization":auth.decode()}
                body=None
                if method=="POST":
                    headers.update({"Origin":source,"Content-Type":"application/x-www-form-urlencoded"})
                    body="csrf="+fleet.CSRF+"&release=v1.0"
                try:
                    c.request(method,"/queue" if method=="POST" else "/",body,headers)
                    r=c.getresponse();r.read();return r.status
                finally:c.close()
            try:
                self.assertEqual(request("GET","node.example.ts.net:8795"),200)
                self.assertEqual(request("GET","evil.example:8795"),403)
                self.assertEqual(request("POST","node.example.ts.net:8795",origin),303)
                self.assertEqual(request("POST","node.example.ts.net:8795",fleet.ORIGIN),403)
                self.assertEqual(request("POST","127.0.0.1:8795",origin),403)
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
