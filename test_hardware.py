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

    def test_quote_matching_recalculates_and_rejects_undersizing(self):
        import json
        quote=dict(schema=1,region='MX',apps=['music'],requestedTB=4,mirror=False,ramGB=8,customerHardware=False,recommendedHardware={'cores':1,'ram':1})
        m=hardware.match_quote(json.dumps(quote))
        self.assertEqual((m['profile'],m['cores'],m['ram'],m['ssd']),('core',4,8,256))
        m=hardware.match_quote(json.dumps(dict(quote,apps=['movies','photos'],requestedTB=8,mirror=True)))
        self.assertEqual((m['profile'],m['cores'],m['ram'],m['ssd']),('family8',6,8,256))
        self.assertIsNone(hardware.match_quote(json.dumps(dict(quote,requestedTB=12)))['profile'])
        self.assertIsNone(hardware.match_quote(json.dumps(dict(quote,customerHardware=True)))['profile'])
        self.assertEqual(hardware.match_quote(json.dumps(dict(quote,apps=['movies','photos'])))['profile'],'core')
        all_apps=dict(quote,apps=list(hardware.WORKLOAD),ramGB=16,ssdGB=256,requestedTB=4)
        standard=hardware.match_quote(json.dumps(all_apps).replace(' ','\u00a0'))
        self.assertEqual(hardware.match_quote(json.dumps(dict(all_apps,currency='MXN')))['currency'],'MXN')
        self.assertEqual(hardware.match_quote(json.dumps(dict(all_apps,region='MX')))['currency'],'MXN')
        with self.assertRaises(ValueError):hardware.match_quote(json.dumps(dict(all_apps,currency='EUR')))
        self.assertEqual((standard['profile'],standard['cores'],standard['ram'],standard['ssd']),('core',6,16,256))
        self.assertEqual(hardware.match_quote(json.dumps(dict(all_apps,ssdGB=512)))['ssd'],512)
        self.assertEqual(hardware.match_quote(json.dumps(dict(all_apps,ramGB=8)))['ram'],8)
        self.assertEqual(hardware.match_quote(json.dumps(dict(quote,recommendedHardware={'ssdGB':512})))['ssd'],512)
        with self.assertRaises(ValueError):hardware.match_quote(json.dumps(dict(all_apps,ssdGB=True)))
        self.assertIn('&lt;script&gt;',hardware.match_panel(None,'fixture','<script>','Invalid JSON'))
        for bad in (dict(quote,apps=['unknown']),dict(quote,ramGB=True),dict(quote,mirror='false'),dict(quote,apps=['music','music'])):
            with self.assertRaises(ValueError):hardware.match_quote(json.dumps(bad))
        self.assertIn('Search matching profile',hardware.match_panel(m,'fixture'))
        self.assertIn('No existing sourcing profile',hardware.match_panel(hardware.match_quote(json.dumps(dict(quote,requestedTB=12))),'fixture'))
