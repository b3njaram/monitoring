#!/usr/bin/env python3
"""One-time import from an offline SQLite snapshot, streamed through Docker stdin."""
import contextlib
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import os
import ops_data as ops

def table(source,name):
    return bool(source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone())
def rows(source,name):
    return list(source.execute("SELECT * FROM "+name)) if table(source,name) else []
def import_legacy(db,source,digest):
    source.row_factory=sqlite3.Row
    source.execute("PRAGMA query_only=ON")
    if source.execute("PRAGMA quick_check").fetchone()[0]!="ok" or source.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("Original ledger has integrity errors; no import performed")
    if not table(source,"orders") or not table(source,"cash"):raise ValueError("Not a JobbiSoft Business ledger")
    originals=rows(source,"orders");payments=rows(source,"cash")
    with db:
        db.execute("BEGIN IMMEDIATE")
        prior=db.execute("SELECT * FROM ops_imports WHERE id=1").fetchone()
        if prior:
            return {"status":"already imported; no later snapshots merged","orders":prior["orders_count"],"payments":prior["payments_count"],"same_snapshot":prior["digest"]==digest}
        # Do not replace or merge active Operations transactions silently.
        if db.execute("SELECT 1 FROM ops_orders LIMIT 1").fetchone():
            raise ValueError("Operations already contains orders. Import before first use, or reconcile manually; nothing overwritten.")
        details={r["order_id"]:r for r in rows(source,"order_details")}
        links={r["order_id"]:r for r in rows(source,"fleet_links") if r["order_id"]}
        imported=0;linked=0
        for o in originals:
            oid=ops.ident(o["id"]);d=details.get(oid);link=links.get(oid)
            aid=None
            if link:
                a=db.execute("SELECT id,serial FROM appliances WHERE id=?",(link["fleet_id"],)).fetchone()
                # Same immutable Fleet ID and, where known, matching historical asset ID.
                if a and (not link["serial"] or a["serial"]==link["serial"]):
                    aid=a["id"]
            if aid is not None:
                cid=ops.ensure_customer(db,aid);linked+=1
            else:
                name=(d["label"] if d else "") or (link["client"] if link else "") or "Imported customer"
                cid=ops.new_customer(db,name,link["location"] if link else "")
            if o["market"] not in ops.MARKETS or type(o["total"]) is not int or o["total"]<=0:raise ValueError("Invalid legacy order")
            db.execute("INSERT INTO ops_orders VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(oid,cid,aid,o["market"],o["total"],o["opened"],d["stage"] if d else "accepted",d["delivered"] if d else None,d["months"] if d else 6,d["hardware_condition"] if d else "customer",d["note"] if d else "","business"))
            imported+=1
        for p in payments:
            ops.order(db,p["order_id"])
            db.execute("INSERT INTO ops_payments VALUES(?,?,?,?,?)",(p["id"],p["order_id"],p["kind"],p["amount"],p["recorded"]))
        for name,target,cols in (
            ("component_warranties","ops_warranties",("order_id","component","provider","expires")),
            ("installation_events","ops_legacy_events",("id","order_id","step","result","note","recorded")),
            ("install_plans","ops_legacy_plans",("order_id","payload")),
        ):
            for row in rows(source,name):
                ops.order(db,row["order_id"])
                db.execute("INSERT INTO "+target+"("+",".join(cols)+") VALUES("+",".join("?" for _ in cols)+")",tuple(row[c] for c in cols))
        db.execute("INSERT INTO ops_imports VALUES(1,?,?,?,?)",(digest,ops.stamp(),imported,len(payments)))
        # Compare exact ledger totals, not just row counts.
        for market in ops.MARKETS:
            old=source.execute("SELECT COALESCE(SUM(total),0) FROM orders WHERE market=?",(market,)).fetchone()[0]
            new=db.execute("SELECT COALESCE(SUM(total),0) FROM ops_orders WHERE market=?",(market,)).fetchone()[0]
            oldcash=source.execute("SELECT COALESCE(SUM(CASE kind WHEN 'refund' THEN -amount ELSE amount END),0) FROM cash JOIN orders ON orders.id=cash.order_id WHERE market=?",(market,)).fetchone()[0]
            newcash=db.execute("SELECT COALESCE(SUM(CASE kind WHEN 'refund' THEN -amount ELSE amount END),0) FROM ops_payments JOIN ops_orders ON ops_orders.id=ops_payments.order_id WHERE market=?",(market,)).fetchone()[0]
            if old!=new or oldcash!=newcash:raise ValueError("Ledger totals mismatch; import rolled back")
        result={"status":"imported","orders":imported,"payments":len(payments),"linked_appliances":linked,"unlinked_orders":imported-linked}
        return result

def main():
    import fleet
    os.umask(0o077)
    # Only a local operator can run this CLI; no HTTP upload or source path.
    with tempfile.TemporaryDirectory(prefix="jobbi-business-") as tmp:
        p=Path(tmp)/"snapshot.sqlite3";h=hashlib.sha256();size=0
        with p.open("wb") as out:
            while block:=sys.stdin.buffer.read(1024*1024):
                size+=len(block)
                if size>512*1024*1024:raise ValueError("Snapshot exceeds 512 MiB")
                h.update(block);out.write(block)
        with contextlib.closing(sqlite3.connect(p.as_uri()+"?mode=ro",uri=True)) as source, contextlib.closing(fleet.connect(sync_operations=False)) as db:
            print(json.dumps(import_legacy(db,source,h.hexdigest())))
if __name__=="__main__":
    try:main()
    except (ValueError,sqlite3.Error,OSError) as e:sys.exit("Import stopped: "+str(e))
