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
