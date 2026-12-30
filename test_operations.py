import datetime as dt
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import fleet
import fleet_sales
import ops_data as ops
import ops_import
import ops_pdf

def form(**kwargs):return {k:[str(v)] for k,v in kwargs.items()}
def add(db,name="Test customer",price=None,cid=None):
    f=form(client=name,location="Test",sold=ops.today(),support=6,warranty=12,ssh_user="jobbi",ssh_port=22)
    values=fleet.record_asset_id(db,fleet.parse_record(f))
    columns="client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated"
    aid=db.execute("INSERT INTO appliances("+columns+") VALUES("+",".join("?" for _ in values)+")",values).lastrowid
    if cid:ops.ensure_customer(db,aid,str(cid))
    if price:fleet_sales.save(db,aid,form(sale_market="US",sale_price=price))
    return aid

def legacy(aid,serial):
    src=sqlite3.connect(":memory:")
    src.executescript("""
    CREATE TABLE orders(id TEXT PRIMARY KEY,market TEXT,total INTEGER,opened TEXT);
    CREATE TABLE cash(id TEXT PRIMARY KEY,order_id TEXT,kind TEXT,amount INTEGER,recorded TEXT);
    CREATE TABLE order_details(order_id TEXT PRIMARY KEY,label TEXT,stage TEXT,delivered TEXT,months INTEGER,hardware_condition TEXT,note TEXT);
    CREATE TABLE fleet_links(fleet_id INTEGER PRIMARY KEY,order_id TEXT,client TEXT,location TEXT,serial TEXT);
    CREATE TABLE component_warranties(order_id TEXT,component TEXT,provider TEXT,expires TEXT);
    CREATE TABLE installation_events(id INTEGER PRIMARY KEY,order_id TEXT,step TEXT,result TEXT,note TEXT,recorded TEXT);
    CREATE TABLE install_plans(order_id TEXT PRIMARY KEY,payload TEXT);
    INSERT INTO orders VALUES('old-us','US',100000,'2025-01-01'),('old-mx','MX',200000,'2025-01-01');
    INSERT INTO cash VALUES('old-receipt','old-us','deposit',35000,'2025-01-01'),('old-refund','old-us','refund',1000,'2025-01-02'),('old-mx-pay','old-mx','balance',200000,'2025-01-01');
    INSERT INTO order_details VALUES('old-us','Customer','delivered','2025-01-01',6,'new','original note');
    INSERT INTO component_warranties VALUES('old-us','SSD','Vendor','2027-01-01');
    INSERT INTO installation_events VALUES(1,'old-us','test','pass','note','2025-01-01');
    INSERT INTO install_plans VALUES('old-us','{}');
    """)
    src.execute("INSERT INTO fleet_links VALUES(?,?,?,?,?)",(aid,"old-us","Customer","Test",serial));src.commit()
    return src

class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.root=patch.object(fleet,"ROOT",Path(self.tmp.name));self.root.start()
    def tearDown(self):
        self.root.stop();self.tmp.cleanup()
    def test_same_customer_two_appliances_and_payments(self):
        with fleet.connect() as db:
            a=add(db,price="100.00");cid=ops.ensure_customer(db,a);ops.sync_sale(db,a)
            b=add(db,price="200.00",cid=cid);ops.sync_sale(db,b);ops.sync_existing(db)
            self.assertEqual(len(ops.orders(db)),2)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ops_customers").fetchone()[0],1)
            o=next(o for o in ops.orders(db) if o["appliance_id"]==a)
            oid=o["id"]
            ops.payment(db,form(order_id=oid,kind="deposit",amount="25.50"))
            ops.payment(db,form(order_id=oid,kind="refund",amount="5.50"))
            with self.assertRaises(ValueError):ops.payment(db,form(order_id=oid,kind="refund",amount="20.01"))
            with self.assertRaises(ValueError):ops.payment(db,form(order_id=oid,kind="balance",amount="80.01"))
            ops.expense(db,form(order_id=oid,category="hardware",amount="40.00"))
            ops.save_customer(db,form(customer_id=cid,name="Renamed",location="Test",contact="contact"))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM appliances WHERE client='Renamed'").fetchone()[0],2)
            self.assertEqual(ops.totals(db)["US"],dict(agreed=30000,net=2000,due=28000,cost=4000,orders=2))
            for kind in ("quote","warranty","acceptance","receipt"):
                payment=db.execute("SELECT id FROM ops_payments WHERE kind='deposit'").fetchone()[0]
                content,filename=ops_pdf.render(db,dict(order=oid,kind=kind,lang="es",payment=payment),fleet.remaining)
                self.assertTrue(content.startswith(b"%PDF"));self.assertTrue(filename.endswith(".pdf"))
            self.assertNotIn("old-receipt",fleet.page(db,"orders",{"id":oid}))
            db.commit()
        with fleet.connect() as db:
            fleet.remove_appliance(db,a,"REMOVE")
            self.assertEqual(ops.paid(db,oid),2000)
            self.assertEqual(len(ops.orders(db)),2)
    def test_quote_link_no_duplicate(self):
        with fleet.connect() as db:
            cid=ops.new_customer(db,"Test customer")
            oid=ops.save_order(db,form(customer_id=cid,market="US",total="300",stage="quoted",months=6))
            a=add(db,price="300",cid=cid)
            ops.sync_existing(db)
            self.assertEqual(len(ops.orders(db)),1)
            ops.link_order(db,oid,str(a));ops.sync_existing(db)
            self.assertEqual(ops.orders(db)[0]["appliance_id"],a)
    def test_import_totals_idempotency_and_historical_links(self):
        with fleet.connect(sync_operations=False) as db:
            a=add(db,price="1000");serial=db.execute("SELECT serial FROM appliances").fetchone()[0];db.commit()
            src=legacy(a,serial)
            result=ops_import.import_legacy(db,src,"hash")
            self.assertEqual(result["linked_appliances"],1)
            self.assertEqual(result["payments"],3)
            self.assertEqual(ops.totals(db)["US"]["net"],34000)
            self.assertEqual(ops.totals(db)["MX"]["net"],200000)
            self.assertEqual(ops_import.import_legacy(db,src,"hash")["status"],"already imported; no later snapshots merged")
        with fleet.connect() as db:
            self.assertEqual(len(ops.orders(db)),2)
            self.assertEqual(ops.order(db,"old-us")["appliance_id"],a)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM ops_warranties").fetchone()[0],1)
            page=fleet.page(db,"orders",{"id":"old-us"})
            self.assertNotIn("old-receipt",page)
            self.assertIn("USD 1,000.00",page)
    def test_failed_migration_rolls_back(self):
        with fleet.connect(sync_operations=False) as db:
            a=add(db);db.commit()
            src=legacy(a,"mismatch")
            src.execute("INSERT INTO cash VALUES('orphan','absent','deposit',200,'2025-01-01')");src.commit()
            with self.assertRaises(ValueError):ops_import.import_legacy(db,src,"bad")
            self.assertEqual(len(ops.orders(db)),0)
            self.assertFalse(db.execute("SELECT * FROM ops_imports").fetchone())
