import unittest,sqlite3
import hardware
class HardwareTests(unittest.TestCase):
    def test_request_and_filter(self):
        db=sqlite3.connect(':memory:');hardware.schema(db)
        with self.assertRaises(ValueError):hardware.request(db,'../../bad','US','US')
        hardware.request(db,'family','both','MX');db.commit()
        with self.assertRaises(ValueError):hardware.request(db,'core','US','US')
        self.assertEqual(hardware.safe_link('javascript:alert(1)'),'')
        self.assertEqual(hardware.safe_link('https://ebay.com.evil.test/itm/1'),'')
        self.assertTrue(hardware.safe_link('https://www.ebay.com/itm/12345678'))
        rows=[dict(url='https://www.ebay.com/itm/12345678',market='US',part='computer',decision='candidate',price=x) for x in ('100','25')]
        self.assertEqual([r['price'] for r in hardware.filtered({'offers':rows},'US','computer','candidate')],['25','100'])

    def test_report_import(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from hardware_worker import sync
        with TemporaryDirectory() as tmp:
            p=Path(tmp);source=p/'old';source.mkdir();report=source/'family-20261201T123456123456Z';report.mkdir()
            (report/'offers.json').write_text('{"offers":[],"coverage":[]}')
            dest=p/'new';sync(source,dest)
            with patch.object(hardware,'root',return_value=dest):
                self.assertEqual(hardware.ids(),[report.name])
                self.assertEqual(hardware.report(report.name)['offers'],[])
                with self.assertRaises(ValueError):hardware.report('../outside')
