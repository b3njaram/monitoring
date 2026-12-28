import sqlite3,unittest
import fleet_sales

class SaleTests(unittest.TestCase):
    def test_sale_terms(self):
        db=sqlite3.connect(':memory:')
        db.execute('CREATE TABLE appliances(id INTEGER PRIMARY KEY)')
        db.execute('INSERT INTO appliances VALUES(1)')
        fleet_sales.schema(db)
        fleet_sales.save(db,1,{'sale_market':['MX'],'sale_price':['12999.95']})
        self.assertEqual(db.execute('SELECT market,total FROM fleet_sales').fetchone(),('MX',1299995))
        fleet_sales.save(db,1,{})
        self.assertEqual(db.execute('SELECT total FROM fleet_sales').fetchone()[0],1299995)
        for v in ('-1','NaN','1.001','1e999','0'):
            with self.assertRaises(ValueError):fleet_sales.parse({'sale_market':['MX'],'sale_price':[v]})
        fleet_sales.save(db,1,{'sale_market':[''],'sale_price':['']})
        self.assertIsNone(db.execute('SELECT * FROM fleet_sales').fetchone())
