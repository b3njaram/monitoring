import datetime as dt, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import fleet, discovery, discover_host

class DiscoveryTests(unittest.TestCase):
    def test_drafts_and_worker(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(fleet,"ROOT",Path(tmp)):
            with fleet.connect() as db:
                discovery.request(db)
            with fleet.connect() as db:
                with self.assertRaises(ValueError):discovery.request(db)
            result={"hostname":"customer-box","release":"a"*40,"services":["Jobbi Music"]}
            with patch.object(discover_host,"candidates",return_value=["jobbi-client-test"]),patch.object(discover_host,"probe",return_value=result):
                discover_host.work()
            with fleet.connect() as db:
                self.assertEqual(discovery.latest(db)["state"],"completed")
                self.assertEqual(db.execute("SELECT count(*) FROM appliances").fetchone()[0],0)
                self.assertIn("customer-box",fleet.page(db,"discovery"))
                self.assertIn("jobbi-client-test",fleet.page(db,"add",{"draft":"jobbi-client-test"}))
                discovery.record(db,"jobbi-client-test",result)
                self.assertEqual(db.execute("SELECT count(*) FROM discovered").fetchone()[0],1)
    def test_candidate_scope(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);config=p/"config";inventory=p/"hosts"
            config.write_text("Host * personal jobbi-client-one\nHost jobbi-client-* jobbi-client-two\n")
            inventory.write_text("jobbi-client-three\n192.168.1.1\n")
            with patch.object(discover_host,"CONFIG",config),patch.object(discover_host,"INVENTORY",inventory):
                self.assertEqual(discover_host.candidates(),["jobbi-client-one","jobbi-client-three","jobbi-client-two"])
    def test_sections(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(fleet,"ROOT",Path(tmp)):
            with fleet.connect() as db:
                for view,title in [("overview","Your operations at a glance"),("appliances","Search inventory"),("discovery","Scan reachable appliances"),("overview","Update appliances"),("add","Installed services")]:
                    self.assertIn(title,fleet.page(db,view))
                with self.assertRaises(ValueError):fleet.page(db,"settings")
                db.execute("INSERT INTO fleet_settings VALUES(?,?)",("support","9"))
                self.assertIn('name="support" type="number" value="9"',fleet.page(db,"add"))
