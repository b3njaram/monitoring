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
