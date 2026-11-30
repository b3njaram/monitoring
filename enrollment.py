"""Outbound device enrollment, independent of SSH and tailnets."""
import datetime as dt, hashlib, hmac, json, re, secrets
import device_health, discovery

def digest(t):return hashlib.sha256(t.encode()).hexdigest()
def token(t):return isinstance(t,str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{43}",t))
def ident(s):return isinstance(s,str) and bool(re.fullmatch(r"[a-f0-9]{32}",s))
def now():return device_health.now()
def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS enrollment_invites(
        code_hash TEXT PRIMARY KEY, expires TEXT NOT NULL, device TEXT, revoked INTEGER NOT NULL DEFAULT 0)""")
    db.execute("""CREATE TABLE IF NOT EXISTS fleet_agents(
        id TEXT PRIMARY KEY, token_hash TEXT NOT NULL, expires TEXT NOT NULL, revoked INTEGER NOT NULL DEFAULT 0,
        hostname TEXT NOT NULL, services TEXT NOT NULL, report TEXT, received TEXT, appliance INTEGER UNIQUE)""")
def invite(db):
    code=secrets.token_urlsafe(32)
    db.execute("INSERT INTO enrollment_invites(code_hash,expires) VALUES(?,?)",(digest(code),(now()+dt.timedelta(hours=24)).isoformat()))
    return code
def enroll(db,code,data,services):
    if not token(code) or not isinstance(data,dict) or set(data)!={"id","token","hostname","services","report","consent"} or data["consent"] is not True:raise ValueError("Invalid enrollment")
    id,t=data["id"],data["token"]
    if not ident(id) or not token(t) or not isinstance(data["hostname"],str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}",data["hostname"]):raise ValueError("Invalid identity")
    if not isinstance(data["services"],list) or len(data["services"])>len(services) or any(not isinstance(s,str) or s not in services for s in data["services"]):raise ValueError("Invalid service inventory")
    report=data["report"];device_health.validate_report(report,id)
    row=db.execute("SELECT * FROM enrollment_invites WHERE code_hash=?",(digest(code),)).fetchone()
    if not row or row["revoked"] or dt.datetime.fromisoformat(row["expires"])<=now():raise ValueError("Invitation unavailable")
    if row["device"]:
        existing=db.execute("SELECT * FROM fleet_agents WHERE id=?",(id,)).fetchone()
        if row["device"]!=id or not existing or existing["revoked"] or not hmac.compare_digest(existing["token_hash"],digest(t)):raise ValueError("Invitation consumed")
        return # safe retry after response loss
    db.execute("INSERT INTO fleet_agents(id,token_hash,expires,hostname,services,report,received) VALUES(?,?,?,?,?,?,?)",(id,digest(t),(now()+dt.timedelta(days=365)).isoformat(),data["hostname"],", ".join(sorted(set(data["services"]))),json.dumps(report),now().isoformat()))
    db.execute("UPDATE enrollment_invites SET device=? WHERE code_hash=?",(id,digest(code)))
    discovery.record(db,"agent-"+id,{"hostname":data["hostname"],"release":report["release"],"services":data["services"]})
def accept(db,t,report):
    if not token(t) or not isinstance(report,dict) or not ident(report.get("appliance_id")):raise ValueError("Invalid device")
    id=report["appliance_id"];row=db.execute("SELECT * FROM fleet_agents WHERE id=?",(id,)).fetchone()
    if not row or row["revoked"] or dt.datetime.fromisoformat(row["expires"])<=now() or not hmac.compare_digest(row["token_hash"],digest(t)):raise ValueError("Not authorized")
    at=device_health.validate_report(report,id)
    previous=json.loads(row["report"])
    if at<=dt.datetime.fromisoformat(previous["at"]):raise ValueError("Non-increasing report")
    db.execute("UPDATE fleet_agents SET report=?,received=? WHERE id=?",(json.dumps(report),now().isoformat(),id))
    db.execute("UPDATE discovered SET release=?,seen=? WHERE alias=?",(report["release"],now().isoformat(),"agent-"+id))
def attach(db,alias,appliance):
    if alias.startswith("agent-"):
        cur=db.execute("UPDATE fleet_agents SET appliance=? WHERE id=? AND appliance IS NULL AND revoked=0",(appliance,alias[6:]))
        if cur.rowcount!=1:raise ValueError("Agent unavailable")
def revoke(db,id):
    db.execute("UPDATE fleet_agents SET revoked=1 WHERE id=?",(id,))
    db.execute("UPDATE discovered SET state='dismissed' WHERE alias=? AND state='draft'",("agent-"+id,))
def withdraw(db,t,id):
    if not token(t) or not ident(id):raise ValueError("Invalid device")
    row=db.execute("SELECT token_hash FROM fleet_agents WHERE id=?",(id,)).fetchone()
    if not row or not hmac.compare_digest(row["token_hash"],digest(t)):raise ValueError("Not authorized")
    revoke(db,id)
