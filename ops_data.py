"""Single SQLite source for Operations. Fleet identifiers, keys and telemetry stay intact."""
import datetime as dt
import re
import secrets
from decimal import Decimal, InvalidOperation
import fleet_sales

STAGES=("quoted","accepted","procurement","installing","delivered","cancelled")
COSTS=("hardware","labor","shipping","support","warranty","overhead","fees","other")
PAYMENTS=("deposit","balance","refund")
MARKETS={"US":"USD","MX":"MXN"}
def schema(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS ops_customers(
      id INTEGER PRIMARY KEY, name TEXT NOT NULL, location TEXT NOT NULL, contact TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS ops_appliance_customers(
      appliance_id INTEGER PRIMARY KEY REFERENCES appliances(id), customer_id INTEGER NOT NULL REFERENCES ops_customers(id));
    CREATE TABLE IF NOT EXISTS ops_orders(
      id TEXT PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES ops_customers(id),
      appliance_id INTEGER UNIQUE REFERENCES appliances(id), market TEXT NOT NULL CHECK(market IN ('US','MX')),
      total INTEGER NOT NULL CHECK(total>0), opened TEXT NOT NULL,
      stage TEXT NOT NULL, delivered TEXT, months INTEGER NOT NULL, condition TEXT NOT NULL,
      note TEXT NOT NULL, origin TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS ops_payments(
      id TEXT PRIMARY KEY, order_id TEXT NOT NULL REFERENCES ops_orders(id), kind TEXT NOT NULL CHECK(kind IN ('deposit','balance','refund')),
      amount INTEGER NOT NULL CHECK(amount>0), recorded TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS ops_expenses(
      id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES ops_orders(id), category TEXT NOT NULL,
      amount INTEGER NOT NULL CHECK(amount>0), recorded TEXT NOT NULL, note TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS ops_warranties(
      order_id TEXT NOT NULL REFERENCES ops_orders(id), component TEXT NOT NULL, provider TEXT NOT NULL,
      expires TEXT NOT NULL, PRIMARY KEY(order_id,component));
    CREATE TABLE IF NOT EXISTS ops_legacy_events(
      id INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES ops_orders(id), step TEXT NOT NULL,
      result TEXT NOT NULL, note TEXT NOT NULL, recorded TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS ops_legacy_plans(
      order_id TEXT PRIMARY KEY REFERENCES ops_orders(id), payload TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS ops_imports(
      id INTEGER PRIMARY KEY CHECK(id=1), digest TEXT NOT NULL, imported TEXT NOT NULL,
      orders_count INTEGER NOT NULL, payments_count INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS ops_audit(
      id INTEGER PRIMARY KEY, order_id TEXT REFERENCES ops_orders(id), action TEXT NOT NULL, recorded TEXT NOT NULL);
    """)
def today():return dt.date.today().isoformat()
def stamp():return dt.datetime.now(dt.timezone.utc).isoformat()
def val(f,key,limit=200):
    v=f.get(key,[""])[0].strip()
    if len(v)>limit or any(ord(c)<32 and c not in "\t\n" for c in v):raise ValueError("Invalid field")
    return v
def date(v, future=False):
    d=dt.date.fromisoformat(v).isoformat()
    if not future and d>today():raise ValueError("Date cannot be in the future")
    return d
def ident(s):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}",s):raise ValueError("Invalid reference")
    return s
def amount(v):
    try:
        if len(v)>32:raise ValueError()
        d=Decimal(v)
        if not d.is_finite() or d<=0 or d>999999999 or d!=d.quantize(Decimal(".01")):raise ValueError()
        return int(d*100)
    except (InvalidOperation,OverflowError,ValueError):raise ValueError("Enter a positive amount with up to two decimal places")
def customer(db,cid):
    r=db.execute("SELECT * FROM ops_customers WHERE id=?",(int(cid),)).fetchone()
    if not r:raise ValueError("Unknown customer")
    return r
def order(db,oid):
    r=db.execute("SELECT * FROM ops_orders WHERE id=?",(ident(oid),)).fetchone()
    if not r:raise ValueError("Unknown order")
    return r
def audit(db,oid,action):
    db.execute("INSERT INTO ops_audit(order_id,action,recorded) VALUES(?,?,?)",(oid,action,stamp()))
def new_customer(db,name,location="",contact=""):
    if not name:raise ValueError("Customer name required")
    return db.execute("INSERT INTO ops_customers(name,location,contact) VALUES(?,?,?)",(name,location,contact)).lastrowid
def save_customer(db,f):
    name,location,contact=val(f,"name"),val(f,"location"),val(f,"contact")
    if not name:raise ValueError("Customer name required")
    cid=val(f,"customer_id")
    if not cid:return new_customer(db,name,location,contact)
    cid=customer(db,cid)["id"]
    db.execute("UPDATE ops_customers SET name=?,location=?,contact=? WHERE id=?",(name,location,contact,cid))
    db.execute("""UPDATE appliances SET client=?,contact=? WHERE id IN
      (SELECT appliance_id FROM ops_appliance_customers WHERE customer_id=?)""",(name,contact,cid))
    return cid
def ensure_customer(db,aid,selected=None):
    a=db.execute("SELECT * FROM appliances WHERE id=?",(aid,)).fetchone()
    if not a:raise ValueError("Unknown appliance")
    old=db.execute("SELECT customer_id FROM ops_appliance_customers WHERE appliance_id=?",(aid,)).fetchone()
    if selected and selected!="new":
        c=customer(db,selected);cid=c["id"]
    elif old and selected!="new":
        c=customer(db,old[0]);cid=c["id"]
    else:
        cid=new_customer(db,a["client"],a["location"],a["contact"])
        c=customer(db,cid)
    db.execute("INSERT INTO ops_appliance_customers VALUES(?,?) ON CONFLICT(appliance_id) DO UPDATE SET customer_id=excluded.customer_id",(aid,cid))
    db.execute("UPDATE appliances SET client=?,contact=? WHERE id=? AND (client<>? OR contact<>?)",(c["name"],c["contact"],aid,c["name"],c["contact"]))
    # Preserve who made the original sale. Reassign only before an order is linked.
    if db.execute("SELECT 1 FROM ops_orders WHERE appliance_id=? AND customer_id<>?",(aid,cid)).fetchone():
        raise ValueError("An order is linked; edit the customer record instead of reassigning the appliance")
    return cid
def sync_sale(db,aid):
    a=db.execute("SELECT * FROM appliances WHERE id=?",(aid,)).fetchone()
    if not a or a["removed"]:return
    cid=ensure_customer(db,aid)
    if db.execute("SELECT 1 FROM ops_orders WHERE appliance_id=?",(aid,)).fetchone():return
    s=db.execute("SELECT * FROM fleet_sales WHERE appliance=?",(aid,)).fetchone()
    if not s:return
    # Never guess between a previously imported/manual order and a new sale.
    if db.execute("""SELECT 1 FROM ops_orders o JOIN ops_customers c ON c.id=o.customer_id
       WHERE o.appliance_id IS NULL AND o.stage<>'cancelled' AND
       (o.customer_id=? OR lower(trim(c.name))=lower(trim(?)))""",(cid,a["client"])).fetchone():return
    oid="ORD-"+secrets.token_hex(12)
    db.execute("INSERT INTO ops_orders VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(oid,cid,aid,s["market"],s["total"],a["sold"],"accepted",None,a["support"],"customer","","fleet"))
    audit(db,oid,"created from priced appliance")
def sync_existing(db):
    # Legacy Fleet records get their own customer unless the operator explicitly links records.
    for a in db.execute("""SELECT a.id FROM appliances a LEFT JOIN ops_appliance_customers c ON c.appliance_id=a.id
          WHERE a.removed IS NULL AND c.appliance_id IS NULL""").fetchall():ensure_customer(db,a[0])
    for a in db.execute("""SELECT a.id FROM appliances a JOIN fleet_sales s ON s.appliance=a.id
          LEFT JOIN ops_orders o ON o.appliance_id=a.id WHERE a.removed IS NULL AND o.id IS NULL""").fetchall():sync_sale(db,a[0])
def link_order(db,oid,aid):
    o=order(db,oid)
    a=db.execute("SELECT * FROM appliances WHERE id=? AND removed IS NULL",(int(aid),)).fetchone()
    if not a or o["appliance_id"] is not None or db.execute("SELECT 1 FROM ops_orders WHERE appliance_id=?",(a["id"],)).fetchone():raise ValueError("Order or appliance already linked")
    cid=ensure_customer(db,a["id"])
    if o["customer_id"]!=cid:raise ValueError("Choose the correct customer on the order before linking")
    db.execute("UPDATE ops_orders SET appliance_id=? WHERE id=?",(a["id"],oid))
    db.execute("INSERT OR IGNORE INTO fleet_sales VALUES(?,?,?)",(a["id"],o["market"],o["total"]))
    audit(db,oid,"linked appliance")
def save_order(db,f):
    oid=val(f,"order_id",64);cid=customer(db,val(f,"customer_id"))["id"]
    stage=val(f,"stage");delivered=val(f,"delivered") or None
    if stage not in STAGES:raise ValueError("Invalid stage")
    if delivered:delivered=date(delivered)
    if stage=="delivered" and not delivered:raise ValueError("Delivery date required")
    months=int(val(f,"months") or "6");condition=val(f,"condition") or "customer";note=val(f,"note",2000)
    if not 0<=months<=120 or condition not in ("customer","new","refurbished"):raise ValueError("Invalid terms")
    aid=val(f,"appliance_id")
    if oid:
        old=order(db,oid)
        if old["appliance_id"] is not None and old["customer_id"]!=cid:raise ValueError("Edit linked customer on the appliance")
        db.execute("UPDATE ops_orders SET customer_id=?,stage=?,delivered=?,months=?,condition=?,note=? WHERE id=?",(cid,stage,delivered,months,condition,note,oid))
        if aid and old["appliance_id"] is None:link_order(db,oid,aid)
        audit(db,oid,"edited order details")
    else:
        market=val(f,"market")
        if market not in MARKETS:raise ValueError("Invalid currency")
        total=amount(val(f,"total"))
        oid="ORD-"+secrets.token_hex(12)
        db.execute("INSERT INTO ops_orders VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(oid,cid,None,market,total,today(),stage,delivered,months,condition,note,"manual"))
        if aid:link_order(db,oid,aid)
        audit(db,oid,"created order")
    return oid
def paid(db,oid):
    return db.execute("SELECT COALESCE(SUM(CASE kind WHEN 'refund' THEN -amount ELSE amount END),0) FROM ops_payments WHERE order_id=?",(oid,)).fetchone()[0]
def payment(db,f):
    oid=val(f,"order_id",64);o=order(db,oid);kind=val(f,"kind");n=amount(val(f,"amount"));when=date(val(f,"recorded") or today());net=paid(db,oid)
    if kind not in PAYMENTS or (kind=="refund" and n>net) or (kind!="refund" and net+n>o["total"]):raise ValueError("Invalid amount for this order balance")
    db.execute("INSERT INTO ops_payments VALUES(?,?,?,?,?)",("PAY-"+secrets.token_hex(16),oid,kind,n,when))
    audit(db,oid,"recorded "+kind)
def expense(db,f):
    oid=val(f,"order_id",64);order(db,oid);kind=val(f,"category")
    if kind not in COSTS:raise ValueError("Invalid cost category")
    db.execute("INSERT INTO ops_expenses(order_id,category,amount,recorded,note) VALUES(?,?,?,?,?)",(oid,kind,amount(val(f,"amount")),date(val(f,"recorded") or today()),val(f,"note",500)))
    audit(db,oid,"recorded cost")
def warranty(db,f):
    oid=val(f,"order_id",64);order(db,oid)
    component,provider=val(f,"component"),val(f,"provider")
    if not component or not provider:raise ValueError("Component and provider required")
    db.execute("""INSERT INTO ops_warranties VALUES(?,?,?,?) ON CONFLICT(order_id,component)
        DO UPDATE SET provider=excluded.provider,expires=excluded.expires""",(oid,component,provider,date(val(f,"expires"),True)))
    audit(db,oid,"saved component warranty")
def orders(db):
    return [dict(r) for r in db.execute("""SELECT o.*,c.name AS label,c.contact,c.location,
          a.serial,a.sold,a.support,a.warranty,a.removed,
          s.market AS fleet_market,s.total AS fleet_total,
          COALESCE((SELECT SUM(CASE kind WHEN 'refund' THEN -amount ELSE amount END) FROM ops_payments WHERE order_id=o.id),0) AS paid,
          COALESCE((SELECT SUM(amount) FROM ops_expenses WHERE order_id=o.id),0) AS costs,
          (SELECT COUNT(*) FROM ops_expenses WHERE order_id=o.id) AS cost_count
        FROM ops_orders o JOIN ops_customers c ON c.id=o.customer_id
        LEFT JOIN appliances a ON a.id=o.appliance_id LEFT JOIN fleet_sales s ON s.appliance=a.id
        ORDER BY o.opened DESC,o.id DESC""")]
def totals(db):
    out={k:dict(agreed=0,net=0,due=0,cost=0,orders=0) for k in MARKETS}
    for o in orders(db):
        x=out[o["market"]];x["net"]+=o["paid"];x["cost"]+=o["costs"]
        if o["stage"]!="cancelled":
            x["agreed"]+=o["total"];x["orders"]+=1;x["due"]+=max(0,o["total"]-o["paid"])
    return out
