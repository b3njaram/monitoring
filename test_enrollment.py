import tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import fleet,enrollment,device_health
class EnrollmentTests(unittest.TestCase):
    def test_enroll_retry_scope_and_revoke(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(fleet,"ROOT",Path(tmp)):
            with fleet.connect() as db:
                id="a"*32;t="b"*43;code=enrollment.invite(db)
                r=dict(schema=1,kind="jobbi-health-share",appliance_id=id,at=device_health.now().isoformat(),release="c"*40,free_percent=50,temperature_c=40,alerts=0,backup="verified",raid="healthy",updates="current")
                data=dict(id=id,token=t,hostname="customer-box",services=["Jobbi Music"],report=r,consent=True)
                enrollment.enroll(db,code,data,fleet.SERVICES)
                enrollment.enroll(db,code,data,fleet.SERVICES)
                with self.assertRaises(ValueError):enrollment.enroll(db,code,{**data,"token":"d"*43},fleet.SERVICES)
                self.assertEqual(db.execute("SELECT count(*) FROM discovered").fetchone()[0],1)
                self.assertEqual(db.execute("SELECT count(*) FROM appliances").fetchone()[0],0)
                with self.assertRaises(ValueError):enrollment.accept(db,t,r)
                r["at"]=device_health.now().isoformat()
                enrollment.accept(db,t,r)
                with self.assertRaises(ValueError):enrollment.accept(db,"d"*43,r)
                enrollment.withdraw(db,t,id)
                with self.assertRaises(ValueError):enrollment.accept(db,t,r)
                self.assertEqual(db.execute("SELECT state FROM discovered").fetchone()[0],"dismissed")

    def test_agent_only_http_receiver(self):
        import http.client,http.server,json,threading,receiver
        with tempfile.TemporaryDirectory() as tmp,patch.object(fleet,"ROOT",Path(tmp)),patch.object(receiver,"MODE","agent-only"):
            with fleet.connect() as db:code=enrollment.invite(db)
            server=http.server.HTTPServer(("127.0.0.1",0),receiver.Receiver)
            worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
            def send(path,token,data,method="POST"):
                c=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=3)
                try:
                    c.request(method,path,json.dumps(data),{"Authorization":"Bearer "+token,"Content-Type":"application/json"})
                    r=c.getresponse();r.read();return r.status
                finally:c.close()
            try:
                id="1"*32;t="x"*43
                r=dict(schema=1,kind="jobbi-health-share",appliance_id=id,at=device_health.now().isoformat(),release="c"*40,free_percent=50,temperature_c=40,alerts=0,backup="verified",raid="healthy",updates="current")
                data=dict(id=id,token=t,hostname="fixture",services=["Jobbi Music"],report=r,consent=True)
                self.assertEqual(send("/",t,{},method="GET"),404)
                self.assertEqual(send("/v1/health",t,r),403)
                self.assertEqual(send("/v1/enroll",code,data),200)
                r["at"]=device_health.now().isoformat()
                self.assertEqual(send("/v1/agent/health",t,r),200)
                self.assertEqual(send("/v1/agent/revoke",t,{"id":id}),200)
                self.assertEqual(send("/v1/agent/health",t,r),403)
            finally:server.shutdown();server.server_close();worker.join()
