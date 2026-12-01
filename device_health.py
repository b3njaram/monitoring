"""Device-scoped, revocable health reporting. No remote execution."""
import datetime as dt, hashlib, hmac, json, math, re, secrets
STATES={"backup":{"verified","stale","review","mount_unavailable","not_verified"},"raid":{"healthy","degraded","syncing","review","unknown"},"updates":{"current","review_available","no_approved_release","not_checked","unknown"}}
def now():return dt.datetime.now(dt.timezone.utc)
def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS device_health(
    appliance INTEGER PRIMARY KEY, token_hash TEXT NOT NULL, expires TEXT NOT NULL,
    report TEXT, received TEXT)""")
def issue(db,appliance):
    if not db.execute("SELECT 1 FROM appliances WHERE id=? AND removed IS NULL",(appliance,)).fetchone():raise ValueError("Unknown appliance")
    token=secrets.token_urlsafe(32)
    db.execute("INSERT INTO device_health(appliance,token_hash,expires) VALUES(?,?,?) ON CONFLICT(appliance) DO UPDATE SET token_hash=excluded.token_hash,expires=excluded.expires,report=NULL,received=NULL",(appliance,hashlib.sha256(token.encode()).hexdigest(),(now()+dt.timedelta(days=90)).isoformat()))
    return token
def revoke(db,appliance):db.execute("DELETE FROM device_health WHERE appliance=?",(appliance,))
def validate_report(report,id):
    if not isinstance(report,dict) or set(report)!={"schema","kind","appliance_id","at","release","free_percent","temperature_c","alerts","backup","raid","updates"} or type(report["schema"]) is not int or report["schema"]!=1 or report["kind"]!="jobbi-health-share":raise ValueError("Invalid report")
    if report["appliance_id"]!=id:raise ValueError("Wrong device")
    at=dt.datetime.fromisoformat(report["at"])
    if at.tzinfo is None or not now()-dt.timedelta(minutes=45)<=at<=now()+dt.timedelta(minutes=1):raise ValueError("Stale report")
    if not isinstance(report["release"],str) or not re.fullmatch(r"[a-f0-9]{40}",report["release"]):raise ValueError("Invalid release")
    for k,lo,hi in (("free_percent",0,100),("temperature_c",-30,150)):
        v=report[k]
        if v is not None and (type(v) not in (float,int) or not math.isfinite(v) or not lo<=v<=hi):raise ValueError("Invalid measurement")
    alerts=report["alerts"]
    if alerts is not None and (type(alerts) is not int or not 0<=alerts<=10000):raise ValueError("Invalid alerts")
    for key,allowed in STATES.items():
        if report[key] not in allowed:raise ValueError("Invalid state")
    return at
def accept(db,report,token):
    if not isinstance(report,dict) or set(report)!={"schema","kind","appliance_id","at","release","free_percent","temperature_c","alerts","backup","raid","updates"} or type(report["schema"]) is not int or report["schema"]!=1 or report["kind"]!="jobbi-health-share":raise ValueError("Invalid report")
    ident=report["appliance_id"]
    if not isinstance(ident,str) or not re.fullmatch(r"[1-9][0-9]{0,15}",ident):raise ValueError("Invalid device")
    row=db.execute("SELECT * FROM device_health WHERE appliance=?",(int(ident),)).fetchone()
    if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{43}",token) or not row or not hmac.compare_digest(row["token_hash"],hashlib.sha256(token.encode()).hexdigest()) or dt.datetime.fromisoformat(row["expires"])<=now():raise ValueError("Not authorized")
    at=validate_report(report,ident)
    if row["report"] and at<=dt.datetime.fromisoformat(json.loads(row["report"])["at"]):raise ValueError("Non-increasing report")
    db.execute("UPDATE device_health SET report=?,received=? WHERE appliance=?",(json.dumps(report),now().isoformat(),int(ident)))
def summary(row):
    if not row:return "Reporting not enabled"
    if dt.datetime.fromisoformat(row["expires"])<=now():return "Reporting credential expired"
    if not row["report"]:return "Awaiting first report"
    r=json.loads(row["report"]);age=now()-dt.datetime.fromisoformat(r["at"])
    return ("Stale report" if age>dt.timedelta(hours=1) else "Recent report")+f" · {r['at']} · release {r['release'][:12]} · disk free {r['free_percent']}% · temperature {r['temperature_c']} C · alerts {r['alerts']} · backup {r['backup']} · RAID {r['raid']} · updates {r['updates']}"
