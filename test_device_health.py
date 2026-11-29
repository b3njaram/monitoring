import datetime as dt,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import fleet,device_health as h
class DeviceTests(unittest.TestCase):
    def test_device_scope_replay_and_revoke(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(fleet,"ROOT",Path(tmp)):
            with fleet.connect() as db:
                for c in ("a","b"):
                    f={k:[v] for k,v in dict(client=c,location="Test",sold=dt.date.today().isoformat(),support="6",warranty="12",ssh_user="jobbi",ssh_port="22").items()}
                    values=fleet.parse_record(f)
                    db.execute("INSERT INTO appliances(client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated) VALUES("+",".join("?" for _ in values)+")",values)
                token=h.issue(db,1);h.issue(db,2)
                data=dict(schema=1,kind="jobbi-health-share",appliance_id="1",at=h.now().isoformat(),release="a"*40,free_percent=60,temperature_c=40,alerts=0,backup="verified",raid="healthy",updates="current")
                with self.assertRaises(ValueError):h.accept(db,{**data,"appliance_id":"2"},token)
                h.accept(db,data,token)
                with self.assertRaises(ValueError):h.accept(db,data,token)
                self.assertIn("Recent report",h.summary(db.execute("SELECT * FROM device_health WHERE appliance=1").fetchone()))
                h.revoke(db,1)
                with self.assertRaises(ValueError):h.accept(db,data,token)
