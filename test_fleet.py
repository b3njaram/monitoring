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
