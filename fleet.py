#!/usr/bin/env python3
"""Private, loopback-only JobbiSoft fleet registry. No customer secrets in Git."""
import calendar, datetime as dt, hashlib, hmac, html, http.server, os, re, secrets, shlex, sqlite3
from pathlib import Path
from urllib.parse import parse_qs
from base64 import b64encode
import device_health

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
def connect():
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
    device_health.schema(db)
    return db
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
def queue(db,release):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}",release):raise ValueError("Invalid release identifier")
    for r in db.execute("SELECT * FROM appliances WHERE consent=1"):
        if remaining(r["sold"],r["support"])[1]>=0 and r["host"] and r["release"]!=release:
            db.execute("INSERT OR IGNORE INTO rollout(appliance,release,status,created) VALUES(?,?,?,?)",(r["id"],release,"planned",dt.datetime.now(dt.timezone.utc).isoformat()))
def esc(x):return html.escape(str(x),quote=True)
def field(k,label,v="",kind="text"):
    return f'<label>{esc(label)}<input name="{k}" type="{kind}" value="{esc(v)}"></label>'
def form_token():return f'<input type="hidden" name="csrf" value="{CSRF}">'
def page(db):
    rows=list(db.execute("SELECT * FROM appliances ORDER BY client"))
    parts=['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>JobbiSoft Fleet</title><style>body{font:16px system-ui;background:#101522;color:#e9eef8;max-width:1120px;margin:auto;padding:24px}section,article{background:#1b2434;border:1px solid #35445b;border-radius:12px;padding:18px;margin:16px 0}form{display:flex;gap:12px;flex-wrap:wrap}label{display:grid;gap:4px;flex:1;min-width:170px}input,button,textarea{font:inherit;background:#101522;color:inherit;border:1px solid #536783;border-radius:6px;padding:9px}button{background:#24538b;cursor:pointer}code{display:block;overflow-wrap:anywhere;user-select:all;background:#101522;padding:10px}small{color:#b5c4d8}summary{cursor:pointer}h1,h2{margin:0 0 12px}p{overflow-wrap:anywhere}.checks{display:flex;flex-wrap:wrap;gap:12px;width:100%}.checks label{display:flex;min-width:auto}</style><h1>JobbiSoft Fleet</h1><p>Private technician console · customer records · support and warranty · release planning</p>']
    active=sum(remaining(r["sold"],r["support"])[1]>=0 for r in rows)
    parts.append(f'<section><h2>{len(rows)} registered appliances · {active} active support plans</h2><small>Backup and release fields are manually recorded; no live telemetry is implied.</small></section>')
    def edit(r):
        get=lambda k,d="":r[k] if r else d
        a=['<form method="post" action="/save">',form_token(),f'<input type="hidden" name="id" value="{get("id")}">']
        for k,label,d,kind in [("client","Client name","","text"),("location","Location","","text"),("contact","Contact","","text"),("serial","Serial / asset ID","","text"),("sold","Date sold",dt.date.today().isoformat(),"date"),("support","Free service months",6,"number"),("warranty","Warranty months",12,"number"),("host","Private SSH hostname","","text"),("ssh_user","SSH username","jobbi","text"),("ssh_port","SSH port",22,"number"),("key_alias","Local SSH key filename","","text"),("release","Installed release","","text"),("last_backup","Last verified backup date","","date")]:
            a.append(field(k,label,get(k,d),kind))
        a.append('<div class="checks">')
        for s in SERVICES:a.append(f'<label><input type="checkbox" name="services" value="{esc(s)}" {"checked" if s in get("services").split(", ") else ""}>{esc(s)}</label>')
        a.append('</div><label>Notes (no passwords)<textarea name="notes">'+esc(get("notes"))+'</textarea></label>')
        a.append(f'<label><input name="consent" type="checkbox" value="yes" {"checked" if get("consent") else ""}>Documented customer authorization for remote support and update planning</label><button>Save appliance</button></form>')
        return "".join(a)
    parts.append('<section><details open><summary>Add appliance</summary>'+edit(None)+'</details></section>')
    for r in rows:
        s,sd=remaining(r["sold"],r["support"]);w,wd=remaining(r["sold"],r["warranty"])
        def term(end,days):return f"{end} ({days} days remaining)" if days>=0 else f"{end} (expired {-days} days ago)"
        report=db.execute('SELECT * FROM device_health WHERE appliance=?',(r['id'],)).fetchone()
        parts.append(f'<article><h2>{esc(r["client"])}</h2><p>{esc(r["location"])} · {esc(r["serial"])} · Sold {esc(r["sold"])}</p><p>Free service: {term(s,sd)}<br>Warranty: {term(w,wd)}<br>Release: {esc(r["release"] or "Unknown")}<br>Last verified backup (manual): {esc(r["last_backup"] or "Unknown")}</p><p>{esc(r["services"])}</p><code>{esc(ssh_command(r))}</code><small>Run in your own terminal; verify the enrolled host key independently.</small><details><summary>Edit record</summary>{edit(r)}</details><p>{esc(device_health.summary(report))}</p><form method="post" action="/reporting">{form_token()}<input type="hidden" name="id" value="{r["id"]}"><label><input type="checkbox" name="health_consent" value="yes">Customer explicitly authorizes health reporting</label><button name="action" value="issue">Issue / rotate reporting token</button><button name="action" value="revoke">Revoke reporting</button></form></article>')
    parts.append('<section><h2>Fleet rollout planner</h2><p>Queue an approved release for all authorized appliances under active support. Planning only: no SSH execution, deployment, or automatic status claims.</p><form method="post" action="/queue">'+form_token()+field("release","Approved release tag")+'<button>Plan update for eligible appliances</button></form>')
    for r in db.execute("SELECT rollout.*,appliances.client FROM rollout JOIN appliances ON appliances.id=rollout.appliance ORDER BY rollout.id DESC"):
        parts.append(f'<p>{esc(r["client"])} · {esc(r["release"])} · {esc(r["status"])}</p>')
    parts.append('</section></html>')
    return "".join(parts)
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send(self,code,data="",headers=()):
        raw=data.encode();self.send_response(code)
        for k,v in [("Content-Type","text/html; charset=utf-8"),("Content-Length",str(len(raw))),("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),("Referrer-Policy","same-origin"),("X-Frame-Options","DENY"),("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"),*headers]:self.send_header(k,v)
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
        if self.path!="/":self.send(404);return
        with connect() as db:self.send(200,page(db))
    def do_POST(self):
        if not self.allowed():return
        if self.headers.get_all("Origin")!=[self.expected_origin] or self.headers.get("Transfer-Encoding"):self.send(403);return
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=16000:raise ValueError()
            if self.headers.get("Content-Type","").split(";")[0]!="application/x-www-form-urlencoded":raise ValueError()
            f=parse_qs(self.rfile.read(length).decode(),keep_blank_values=True,max_num_fields=50)
            if not hmac.compare_digest(f.get("csrf",[""])[0],CSRF):self.send(403);return
            with connect() as db:
                if self.path=="/save":
                    values=parse_record(f);rid=f.get("id",[""])[0]
                    cols="client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated"
                    if rid:
                        db.execute("UPDATE appliances SET "+",".join(c+"=?" for c in cols.split(","))+" WHERE id=?",(*values,int(rid)))
                        if not values[14]:db.execute("UPDATE rollout SET status='cancelled' WHERE appliance=? AND status='planned'",(int(rid),))
                    else:db.execute("INSERT INTO appliances("+cols+") VALUES("+",".join("?" for _ in values)+")",values)
                elif self.path=="/reporting":
                    rid=int(f.get("id",[""])[0]);action=f.get("action",[""])[0]
                    if action=="revoke":device_health.revoke(db,rid)
                    elif action=="issue" and f.get("health_consent")==["yes"]:
                        token=device_health.issue(db,rid);db.commit()
                        self.send(200,"<h1>Private reporting credential</h1><p>Appliance ID: "+str(rid)+"</p><p>Copy once via a trusted channel; expires in 90 days.</p><pre>"+esc(token)+"</pre><a href=\"/\">Return</a>");return
                    else:raise ValueError("Explicit consent required")
                elif self.path=="/queue":queue(db,f.get("release",[""])[0])
                else:self.send(404);return
            self.send(303,headers=[("Location","/")])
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
    print("Fleet console:",", ".join(ORIGINS.values()),"Password file:",p,flush=True)
    bind=os.environ.get("JOBBI_FLEET_BIND","127.0.0.1")
    if bind not in ("127.0.0.1","0.0.0.0"):raise SystemExit("Invalid bind address")
    http.server.ThreadingHTTPServer((bind,PORT),Handler).serve_forever()
if __name__=="__main__":main()
