#!/usr/bin/env python3
"""Private, loopback-only JobbiSoft fleet registry. No customer secrets in Git."""
import calendar, datetime as dt, hashlib, hmac, html, http.server, json, os, re, secrets, shlex, sqlite3
from pathlib import Path
from urllib.parse import parse_qs, urlsplit, urlencode
from base64 import b64encode
import ops_data, ops_pdf
import fleet_sales, device_health, discovery, fleet_ui, enrollment, hardware, ssh_support, maintenance_requests, guided_ssh

ROOT=Path(os.environ.get("JOBBI_FLEET_DATA",str(Path.home()/".local/share/jobbi-fleet"))).expanduser()
PORT=8795
ORIGIN=f"http://127.0.0.1:{PORT}"
def allowed_origins(extra=""):
    origins={f"127.0.0.1:{PORT}":ORIGIN}
    if extra:
        if not re.fullmatch(r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.){2,}ts\.net:8795",extra):
            raise ValueError("Require exact private Tailscale HTTPS origin on port 8795")
        origins[extra.removeprefix("https://")]=extra
    return origins
ORIGINS=allowed_origins(os.environ.get("JOBBI_FLEET_HTTPS_ORIGIN",""))
CSRF=secrets.token_urlsafe(32)
SERVICES=("Jobbi Music","StreamHub","Immich","Nextcloud","Vikunja","Uptime Kuma","Vaultwarden","Soulseek","Invidious","Pi-hole","Prowlarr","Tailscale")
def connect(sync_operations=True):
    db=sqlite3.connect(ROOT/"fleet.sqlite3",timeout=10)
    db.row_factory=sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS appliances(
    id INTEGER PRIMARY KEY, client TEXT NOT NULL, location TEXT NOT NULL,
    sold TEXT NOT NULL, support INTEGER NOT NULL, warranty INTEGER NOT NULL,
    host TEXT NOT NULL, ssh_user TEXT NOT NULL, ssh_port INTEGER NOT NULL,
    key_alias TEXT NOT NULL, services TEXT NOT NULL, release TEXT NOT NULL,
    serial TEXT NOT NULL, contact TEXT NOT NULL, notes TEXT NOT NULL,
    consent INTEGER NOT NULL, last_backup TEXT NOT NULL, updated TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS rollout(
    id INTEGER PRIMARY KEY, appliance INTEGER NOT NULL, release TEXT NOT NULL,
    status TEXT NOT NULL, created TEXT NOT NULL, UNIQUE(appliance,release))""")
    if 'verification' not in {r[1] for r in db.execute('PRAGMA table_info(rollout)')}:
        db.execute('ALTER TABLE rollout ADD COLUMN verification TEXT')
    if 'installation' not in {r[1] for r in db.execute('PRAGMA table_info(rollout)')}:
        db.execute('ALTER TABLE rollout ADD COLUMN installation TEXT')
    device_health.schema(db)
    discovery.schema(db)
    enrollment.schema(db)
    ssh_support.schema(db)
    maintenance_requests.schema(db)
    guided_ssh.schema(db)
    hardware.schema(db)
    fleet_sales.schema(db)
    if 'removed' not in {r[1] for r in db.execute('PRAGMA table_info(appliances)')}:
        db.execute('ALTER TABLE appliances ADD COLUMN removed TEXT')
    ops_data.schema(db)
    db.execute("BEGIN IMMEDIATE")
    cleanup_removed_appliances(db)
    for row in db.execute("SELECT id FROM appliances WHERE removed IS NULL AND TRIM(serial)='' ").fetchall():
        db.execute("UPDATE appliances SET serial=? WHERE id=? AND TRIM(serial)=''",(new_asset_id(db),row["id"]))
    if sync_operations:ops_data.sync_existing(db)
    db.commit()
    return db
def new_asset_id(db):
    """Generate an opaque, unique inventory reference; never invent a hardware serial."""
    while True:
        candidate='JS-'+secrets.token_hex(6).upper()
        if not db.execute('SELECT 1 FROM appliances WHERE serial=? COLLATE NOCASE',(candidate,)).fetchone():
            return candidate

def record_asset_id(db,values,existing=None):
    return (*values[:11],existing or new_asset_id(db),*values[12:])

def add_months(day,n):
    year,month=divmod(day.year*12+day.month-1+n,12)
    return dt.date(year,month+1,min(day.day,calendar.monthrange(year,month+1)[1]))
def remaining(day,months,today=None):
    end=add_months(dt.date.fromisoformat(day),months)
    return end,(end-(today or dt.date.today())).days
def parse_record(f):
    def val(k,n=200):
        v=f.get(k,[""])[0].strip()
        if len(v)>n or any(ord(c)<32 and c not in "\n\t" for c in v):raise ValueError("Invalid "+k)
        return v
    client=val("client");location=val("location");sold=dt.date.fromisoformat(val("sold")).isoformat()
    support=int(val("support"));warranty=int(val("warranty"));port=int(val("ssh_port"))
    host=val("host");user=val("ssh_user");alias=val("key_alias")
    if not client or not location or not 0<=support<=120 or not 0<=warranty<=120 or not 1<=port<=65535:raise ValueError("Invalid appliance details")
    if host and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}",host):raise ValueError("Use a DNS name or IPv4 address")
    if not re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}",user):raise ValueError("Invalid SSH username")
    if alias and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}",alias):raise ValueError("Use a local key filename, not key contents")
    backup=val("last_backup")
    if backup:backup=dt.date.fromisoformat(backup).isoformat()
    return (client,location,sold,support,warranty,host,user,port,alias,", ".join(s for s in SERVICES if s in f.get("services",[])),val("release"),val("serial"),val("contact"),val("notes",2000),int(val("consent")=="yes"),backup,dt.datetime.now(dt.timezone.utc).isoformat())
def ssh_command(row):
    if not row["consent"] or not row["host"]:return "Remote support not authorized / configured"
    args=["ssh","-o","StrictHostKeyChecking=yes","-p",str(row["ssh_port"])]
    if row["key_alias"]:args+=["-i","~/.ssh/"+row["key_alias"]]
    return shlex.join(args+[row["ssh_user"]+"@"+row["host"]])
def queue(db,release,target=None):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}",release):raise ValueError("Invalid release identifier")
    for r in db.execute("SELECT * FROM appliances WHERE consent=1 AND removed IS NULL"):
        if (target is None or r["id"]==target) and remaining(r["sold"],r["support"])[1]>=0 and r["host"] and r["release"]!=release:
            db.execute("INSERT OR IGNORE INTO rollout(appliance,release,status,created) VALUES(?,?,?,?)",(r["id"],release,"planned",dt.datetime.now(dt.timezone.utc).isoformat()))
def verify_rollouts(db, plan_ids, scheduled):
    return request_rollouts(db,plan_ids,scheduled,'host-verify')


def request_rollouts(db, plan_ids, scheduled, operation):
    if operation=='host-verify':
        column='verification'
    elif operation=='package-update':
        column='installation'
    else:
        raise ValueError("Invalid rollout operation")
    if not 1 <= len(plan_ids) <= 25 or len(set(plan_ids)) != len(plan_ids):
        raise ValueError("Choose one to 25 distinct rollout plans")
    db.execute("SAVEPOINT verify_rollouts")
    try:
        for plan_id in plan_ids:
            plan = db.execute("""SELECT r.*, a.sold, a.support, f.id AS agent
                                 FROM rollout AS r JOIN appliances AS a ON r.appliance=a.id
                                 JOIN fleet_agents AS f ON a.id=f.appliance
                                 WHERE r.id=? AND r.status='planned' AND a.removed IS NULL AND a.consent=1""",
                              (plan_id,)).fetchone()
            if not plan  or remaining(plan['sold'],plan['support'])[1]<0:
                raise ValueError("Choose an enrolled rollout with active support")
            maintenance_requests.validate(operation,plan['release'])
            maintenance_requests.expire(db,plan['agent'])
            previous = db.execute("SELECT state FROM maintenance_requests WHERE id=?",
                                  (plan[column],)).fetchone()
            if previous and previous['state'] in ('pending','claimed','succeeded'):
                raise ValueError("Verification already requested or completed")
            ident = maintenance_requests.queue(db,plan['appliance'],operation,plan['release'],scheduled)
            db.execute("UPDATE rollout SET "+column+"=? WHERE id=?",(ident,plan_id))
    except Exception:
        db.execute("ROLLBACK TO verify_rollouts")
        raise
    finally:
        db.execute("RELEASE verify_rollouts")


def cleanup_removed_appliances(db):
    # Repair legacy tombstones as well as new removals. Only irrevocably
    # removed, revoked devices are eligible; retain their audit records.
    agents=db.execute("""SELECT f.id FROM fleet_agents f JOIN appliances a ON a.id=f.appliance
        WHERE f.revoked=1 AND a.removed IS NOT NULL AND (
          EXISTS (SELECT 1 FROM ssh_assignments s WHERE s.agent=f.id) OR
          EXISTS (SELECT 1 FROM ssh_sessions s WHERE s.agent=f.id) OR
          EXISTS (SELECT 1 FROM ssh_provisioned s WHERE s.agent=f.id) OR
          EXISTS (SELECT 1 FROM ssh_quick s WHERE s.agent=f.id) OR
          EXISTS (SELECT 1 FROM maintenance_requests m WHERE m.agent=f.id AND m.state IN ('pending','claimed'))
        )""").fetchall()
    for row in agents:
        agent=row['id']
        ssh_support.release_removed_assignment(db,agent)
        now=enrollment.now().isoformat()
        db.execute("UPDATE maintenance_requests SET state='cancelled',updated=? WHERE agent=? AND state='pending'",(now,agent))
        # A claimed operation may already have executed. Do not say it was cancelled.
        db.execute("UPDATE maintenance_requests SET state='unknown',updated=? WHERE agent=? AND state='claimed'",(now,agent))

def remove_appliance(db,rid,confirmed):
    if confirmed!='REMOVE':raise ValueError("Explicit removal confirmation required")
    db.execute("BEGIN IMMEDIATE")
    row=db.execute("SELECT * FROM appliances WHERE id=? AND removed IS NULL",(rid,)).fetchone()
    if not row:raise ValueError("Unknown appliance")
    # Keep a tombstone to avoid reusing device IDs or losing rollout history.
    device_health.revoke(db,rid)
    for agent in db.execute("SELECT id FROM fleet_agents WHERE appliance=?",(rid,)).fetchall():enrollment.revoke(db,agent[0])
    db.execute("UPDATE enrollment_invites SET revoked=1 WHERE device IN (SELECT id FROM fleet_agents WHERE appliance=?)",(rid,))
    db.execute("UPDATE rollout SET status='cancelled' WHERE appliance=? AND status='planned'",(rid,))
    db.execute("UPDATE discovered SET state='dismissed' WHERE appliance=? OR (alias=? AND ?<>'')",(rid,row['host'],row['host']))
    db.execute("UPDATE appliances SET removed=?,consent=0 WHERE id=?",(discovery.now(),rid))
    cleanup_removed_appliances(db)
    db.execute("DELETE FROM guided_ssh WHERE agent IN (SELECT id FROM fleet_agents WHERE appliance=?)",(rid,))
def esc(x):return html.escape(str(x),quote=True)
def field(k,label,v="",kind="text"):
    return f'<label>{esc(label)}<input name="{k}" type="{kind}" value="{esc(v)}"></label>'
def form_token():return f'<input type="hidden" name="csrf" value="{CSRF}">'
def page(db,view="overview",params=None):
    return fleet_ui.render(db,CSRF,SERVICES,remaining,ssh_command,view,params)
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,code,data="",headers=(),mime="text/html; charset=utf-8"):
        raw=data if isinstance(data,bytes) else data.encode();self.send_response(code)
        for k,v in [("Content-Type",mime),("Content-Length",str(len(raw))),("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),("Referrer-Policy","same-origin"),("X-Frame-Options","DENY"),("Content-Security-Policy","default-src 'none'; style-src 'self'; script-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"),*headers]:self.send_header(k,v)
        self.end_headers();self.wfile.write(raw)
    def allowed(self):
        hosts=self.headers.get_all("Host",[])
        if len(hosts)!=1 or hosts[0] not in ORIGINS:self.send(403);return False
        self.expected_origin=ORIGINS[hosts[0]]
        supplied=self.headers.get("Authorization","")
        if not hmac.compare_digest(supplied.encode(),AUTH):
            self.send(401,"Authentication required",[("WWW-Authenticate",'Basic realm="JobbiSoft Fleet", charset="UTF-8"')]);return False
        return True
    def do_GET(self):
        if not self.allowed():return
        parsed=urlsplit(self.path)
        assets={"/fleet.css":("fleet.css","text/css; charset=utf-8"),"/fleet.js":("fleet.js","text/javascript; charset=utf-8")}
        if parsed.path in assets:
            name,mime=assets[parsed.path]
            self.send(200,Path(__file__).with_name(name).read_text(),mime=mime);return
        if parsed.path not in ("/","/ops/document"):self.send(404);return
        try:
            params={k:v[0] for k,v in parse_qs(parsed.query,max_num_fields=10).items() if not k.startswith("_")}
            if parsed.path=="/ops/document":
                with connect() as db:content,filename=ops_pdf.render(db,params,remaining)
                self.send(200,content,[("Content-Disposition",f'attachment; filename="{filename}"')],mime="application/pdf");return
            if params.get("view")=="settings":
                self.send(303,headers=[("Location","/?view=overview")]);return
            if params.get("view")=="rollouts":
                self.send(303,headers=[("Location","/?view=overview&updates=1#appliance-updates")]);return
            with connect() as db:self.send(200,page(db,params.get("view","overview"),params))
        except ValueError:self.send(404,"Unknown page or appliance.")

    def do_POST(self):
        if not self.allowed():return
        if self.headers.get_all("Origin")!=[self.expected_origin] or self.headers.get("Transfer-Encoding"):self.send(403);return
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=16000:raise ValueError()
            if self.headers.get("Content-Type","").split(";")[0]!="application/x-www-form-urlencoded":raise ValueError()
            f=parse_qs(self.rfile.read(length).decode(),keep_blank_values=True,max_num_fields=1000 if self.path=="/bulk-update" else 50)
            if not hmac.compare_digest(f.get("csrf",[""])[0],CSRF):self.send(403);return
            destination=None
            with connect() as db:
                if self.path.startswith("/ops/"):
                    db.execute("BEGIN IMMEDIATE")
                    action=self.path.removeprefix("/ops/")
                    if action=="customer":
                        cid=ops_data.save_customer(db,f)
                        destination={"view":"customers","id":cid}
                    elif action=="order":
                        oid=ops_data.save_order(db,f)
                        destination={"view":"orders","id":oid}
                    elif action in ("payment","expense","warranty"):
                        {"payment":ops_data.payment,"expense":ops_data.expense,"warranty":ops_data.warranty}[action](db,f)
                        oid=ops_data.val(f,"order_id",64)
                        destination={"view":"profitability","order":oid} if action=="expense" else {"view":"orders","id":oid}
                    else:self.send(404);return
                elif self.path=="/save" and f.get("intent")==["draft"]:
                    if f.get("id",[""])[0]:raise ValueError("Existing appliances are edited directly")
                    keys=("client","location","contact","sold","host","ssh_user","ssh_port","key_alias","support","warranty","release","last_backup","notes","draft_alias","sale_market","sale_price","customer_id")
                    payload={}
                    for key in keys:
                        value=f.get(key,[""])[0].strip()
                        if len(value)>(2000 if key=="notes" else 200) or any(ord(c)<32 and c not in "\n\t" for c in value):raise ValueError("Invalid draft field")
                        payload[key]=value
                    payload["services"]=", ".join(s for s in SERVICES if s in f.get("services",[]))
                    # Authorization is never carried forward from an incomplete registration.
                    payload["consent"]=0
                    if payload["draft_alias"] and not db.execute("SELECT 1 FROM discovered WHERE alias=? AND state='draft'",(payload["draft_alias"],)).fetchone():raise ValueError("Invalid discovery draft")
                    rid=f.get("form_draft",[""])[0]
                    if rid:
                        cur=db.execute("UPDATE registration_drafts SET payload=?,updated=? WHERE id=?",(json.dumps(payload),discovery.now(),int(rid)))
                        if cur.rowcount!=1:raise ValueError("Unknown draft")
                    else:db.execute("INSERT INTO registration_drafts(payload,updated) VALUES(?,?)",(json.dumps(payload),discovery.now()))
                elif self.path=="/discard-draft":
                    db.execute("DELETE FROM registration_drafts WHERE id=?",(int(f.get("id",[""])[0]),))
                elif self.path=="/save":
                    db.execute("BEGIN IMMEDIATE")
                    selected=ops_data.val(f,"customer_id")
                    if selected and selected!="new":
                        customer=ops_data.customer(db,selected)
                        f["client"]=[customer["name"]];f["contact"]=[customer["contact"]]
                    values=parse_record(f);rid=f.get("id",[""])[0]
                    cols="client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated"
                    if rid:
                        existing=db.execute("SELECT serial FROM appliances WHERE id=? AND removed IS NULL",(int(rid),)).fetchone()
                        if not existing:raise ValueError("Unknown appliance")
                        values=record_asset_id(db,values,existing["serial"])
                        db.execute("UPDATE appliances SET "+",".join(c+"=?" for c in cols.split(","))+" WHERE id=?",(*values,int(rid)))
                        if not values[14]:db.execute("UPDATE rollout SET status='cancelled' WHERE appliance=? AND status='planned'",(int(rid),))
                    else:
                        alias=f.get("draft_alias",[""])[0]
                        if alias:
                            draft=db.execute("SELECT * FROM discovered WHERE alias=? AND state='draft'",(alias,)).fetchone()
                            if not draft:raise ValueError("Unknown or already imported draft")
                        values=record_asset_id(db,values)
                        cur=db.execute("INSERT INTO appliances("+cols+") VALUES("+",".join("?" for _ in values)+")",values)
                        if alias:
                            enrollment.attach(db,alias,cur.lastrowid)
                            db.execute("UPDATE discovered SET state='imported',appliance=? WHERE alias=?",(cur.lastrowid,alias))
                        if f.get("form_draft",[""])[0]:db.execute("DELETE FROM registration_drafts WHERE id=?",(int(f["form_draft"][0]),))
                    aid=int(rid) if rid else cur.lastrowid
                    if not db.execute("SELECT 1 FROM ops_orders WHERE appliance_id=?",(aid,)).fetchone():fleet_sales.save(db,aid,f)
                    ops_data.ensure_customer(db,aid,selected)
                    ops_data.sync_sale(db,aid)
                elif self.path=="/bulk-update":
                    if set(f)-{"csrf","scope","appliance"} or len(f.get("scope",[]))!=1:
                        raise ValueError("Invalid update selection")
                    scope=f["scope"][0]
                    selected=f.get("appliance",[]) if scope=="selected" else []
                    if not all(re.fullmatch("[0-9]{1,12}",v) for v in selected):
                        raise ValueError("Invalid appliance")
                    db.execute("BEGIN IMMEDIATE")
                    queued,skipped=maintenance_requests.bulk_update(db,scope,[int(v) for v in selected])
                    db.commit()
                    self.send(303,headers=[("Location",f"/?view=overview&updates=1&queued={queued}&skipped={skipped}#appliance-updates")]);return
                elif self.path=="/bulk-update-cancel":
                    db.execute("BEGIN IMMEDIATE")
                    ident=f.get("request",[""])[0]
                    rid=int(f.get("id",[""])[0])
                    if not db.execute("SELECT 1 FROM maintenance_requests WHERE id=? AND operation IN ('vendor-update','package-update','check-updates')",(ident,)).fetchone():
                        raise ValueError("Unknown update request")
                    maintenance_requests.cancel(db,rid,ident)
                    db.commit()
                    self.send(303,headers=[("Location","/?view=overview&updates=1#appliance-updates")]);return
                elif self.path in ("/maintenance-request","/maintenance-cancel"):
                    db.execute("BEGIN IMMEDIATE")
                    rid=int(f.get("id",[""])[0])
                    if self.path=="/maintenance-request":
                        operation=f.get("operation",[""])[0]
                        target=f.get("revision" if operation in ("host-verify","host-activate","host-prepare-rollback","package-update") else "target",[""])[0].strip()
                        maintenance_requests.queue(db,rid,operation,target,f.get("scheduled",[""])[0])
                    else:maintenance_requests.cancel(db,rid,f.get("request",[""])[0])
                    db.commit();self.send(303,headers=[("Location","/?view=device&id="+str(rid))]);return
                elif self.path in ("/guided-ssh-setup","/guided-ssh-test"):
                    db.execute("BEGIN IMMEDIATE")
                    rid=int(f.get("id",[""])[0])
                    try:
                        (guided_ssh.queue if self.path=="/guided-ssh-setup" else guided_ssh.ask_test)(db,rid)
                    except ValueError as exc:
                        db.rollback();self.send(400,page(db,"device",{"id":str(rid),"_guided_error":str(exc)}));return
                    db.commit();self.send(303,headers=[("Location","/?view=device&id="+str(rid)+"#cross-network")]);return
                elif self.path=="/ssh-import":
                    db.execute("BEGIN IMMEDIATE")
                    rid=int(f.get("id",[""])[0]);ssh_support.import_assignment(db,rid,json.loads(f.get("assignment",[""])[0]))
                    db.commit();self.send(303,headers=[("Location","/?view=device&id="+str(rid))]);return
                elif self.path=="/ssh-assignment":
                    db.execute("BEGIN IMMEDIATE")
                    rid=int(f.get("id",[""])[0]);ssh_support.assign(db,rid,int(f.get("port",[""])[0]),f.get("user",[""])[0])
                    db.commit();self.send(303,headers=[("Location","/?view=device&id="+str(rid))]);return
                elif self.path=="/remove-appliance":
                    remove_appliance(db,int(f.get("id",[""])[0]),f.get("confirm",[""])[0])
                elif self.path=="/hardware-match":
                    raw=f.get("quote",[""])[0]
                    try:match=hardware.match_quote(raw)
                    except ValueError:
                        self.send(400,page(db,"hardware",{"_quote_raw":raw[:10000],"_quote_error":"Invalid configuration JSON. Copy the JSON from the quote website and check that the whole object was pasted."}));return
                    self.send(200,page(db,"hardware",{"_quote_match":match,"_quote_raw":raw}));return
                elif self.path=="/hardware-search":
                    hardware.request(db,f.get("profile",[""])[0],f.get("markets",[""])[0],f.get("target",[""])[0])
                elif self.path=="/invite":
                    code=enrollment.invite(db);db.commit()
                    self.send(200,'<!doctype html><meta name="viewport" content="width=device-width"><link rel="stylesheet" href="/fleet.css"><main><section><h2>One-time enrollment invitation</h2><p>Valid for 24 hours. Give only to the intended customer through a trusted channel. This permits health reporting only.</p><code>'+esc(code)+'</code><a class="button" href="/?view=discovery">Return to discovery</a></section></main>');return
                elif self.path=="/agent-revoke":
                    id=f.get("agent",[""])[0]
                    if not enrollment.ident(id):raise ValueError("Invalid agent")
                    enrollment.revoke(db,id)
                elif self.path=="/reporting":
                    rid=int(f.get("id",[""])[0]);action=f.get("action",[""])[0]
                    if action=="revoke":device_health.revoke(db,rid)
                    elif action=="issue" and f.get("health_consent")==["yes"]:
                        token=device_health.issue(db,rid);db.commit()
                        self.send(200,"<h1>Private reporting credential</h1><p>Appliance ID: "+str(rid)+"</p><p>Copy once via a trusted channel; expires in 90 days.</p><pre>"+esc(token)+"</pre><a href=\"/\">Return</a>");return
                    else:raise ValueError("Explicit consent required")
                elif self.path=="/queue":
                    target=f.get("target",[""])[0]
                    if target:
                        device=db.execute("SELECT * FROM appliances WHERE id=? AND removed IS NULL",(int(target),)).fetchone()
                        if not device or not device["consent"] or not device["host"] or remaining(device["sold"],device["support"])[1]<0:raise ValueError("Appliance is not eligible")
                    queue(db,f.get("release",[""])[0],int(target) if target else None)
                elif self.path=="/scan":
                    target=f.get("target",[""])[0]
                    if target and not db.execute("SELECT 1 FROM appliances WHERE host=? AND consent=1 AND removed IS NULL",(target,)).fetchone():raise ValueError("Not authorized")
                    discovery.request(db,target)
                elif self.path=="/dismiss":
                    alias=f.get("alias",[""])[0]
                    if alias.startswith("agent-"):raise ValueError("Revoke the agent instead")
                    db.execute("UPDATE discovered SET state='dismissed' WHERE alias=? AND state='draft'",(alias,))
                elif self.path in ("/verify-rollout","/install-rollout"):
                    db.execute("BEGIN IMMEDIATE")
                    selected=f.get("id",[])
                    if not all(re.fullmatch('[0-9]{1,12}',value) for value in selected):
                        raise ValueError("Invalid rollout identifiers")
                    operation='package-update' if self.path=="/install-rollout" else 'host-verify'
                    request_rollouts(db,[int(value) for value in selected],f.get("scheduled",[""])[0],operation)
                elif self.path=="/cancel-rollout":
                    db.execute("BEGIN IMMEDIATE")
                    ident=int(f.get("id",[""])[0])
                    db.execute("""UPDATE maintenance_requests SET state='cancelled',updated=? WHERE state='pending'
                                  AND id IN (SELECT verification FROM rollout WHERE id=? AND status='planned'
                                             UNION ALL SELECT installation FROM rollout WHERE id=? AND status='planned')""",
                               (dt.datetime.now(dt.timezone.utc).isoformat(),ident,ident))
                    db.execute("UPDATE rollout SET status='cancelled' WHERE id=? AND status='planned'",(ident,))
                else:self.send(404);return
            if destination is not None:
                self.send(303,headers=[("Location","/?"+urlencode(destination))]);return
            views={"/remove-appliance":"appliances","/hardware-search":"hardware","/save":"appliances","/scan":"discovery","/dismiss":"discovery","/queue":"overview&advanced=1#advanced-release-requests","/cancel-rollout":"overview&advanced=1#advanced-release-requests","/verify-rollout":"overview&advanced=1#advanced-release-requests","/install-rollout":"overview&advanced=1#advanced-release-requests","/reporting":"appliances","/discard-draft":"appliances","/agent-revoke":"discovery"}
            self.send(303,headers=[("Location","/?view="+views.get(self.path,"overview"))])
        except (ValueError,UnicodeError,sqlite3.Error):self.send(400,"Invalid request. Return to the dashboard and review the values.")
def main():
    global AUTH
    os.umask(0o077);ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    if ROOT.is_symlink() or ROOT.stat().st_mode & 0o077:raise SystemExit("Use a private data directory (0700)")
    p=ROOT/"admin-password"
    if not p.exists():
        with p.open("x") as f:f.write(secrets.token_urlsafe(32)+"\n")
    if p.is_symlink() or p.stat().st_mode & 0o077:raise SystemExit("Password file must be private")
    AUTH=b"Basic "+b64encode(("admin:"+p.read_text().strip()).encode())
    with connect():pass
    print("Operations console:",", ".join(ORIGINS.values()),"Password file:",p,flush=True)
    bind=os.environ.get("JOBBI_FLEET_BIND","127.0.0.1")
    if bind not in ("127.0.0.1","0.0.0.0"):raise SystemExit("Invalid bind address")
    http.server.ThreadingHTTPServer((bind,PORT),Handler).serve_forever()
if __name__=="__main__":main()


