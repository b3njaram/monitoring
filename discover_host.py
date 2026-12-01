#!/usr/bin/env python3
"""Host-only worker: fixed read-only SSH probe of explicitly approved aliases."""
import concurrent.futures, datetime as dt, fcntl, json, os, re, shlex, sqlite3, subprocess
from pathlib import Path
import fleet, discovery

ALIAS=re.compile(r"jobbi-client-[A-Za-z0-9][A-Za-z0-9.-]{0,80}")
CONFIG=Path.home()/".ssh/config"
INVENTORY=Path.home()/".config/jobbi-fleet/discovery-hosts"
PROBE=r"""
import json, pathlib, re, socket, subprocess
root=pathlib.Path('/srv/jobbi-data')
matches=[]
if root.is_dir():
    for i in sorted(root.iterdir())[:100]:
        p=i/'release.json'
        if i.is_symlink() or p.is_symlink() or not p.is_file() or p.stat().st_size>65536 or not (i/'deployment/compose.yaml').is_file():continue
        try:
            release=json.loads(p.read_text()).get('aio_commit','')
            if re.fullmatch(r'[a-f0-9]{40}',release):matches.append((i.name,release))
        except (OSError,ValueError,TypeError):continue
if len(matches)!=1:raise SystemExit(2)
mapping={'jobbi-music':'Jobbi Music','backend':'StreamHub','immich-server':'Immich','nextcloud':'Nextcloud','vikunja':'Vikunja','uptime-kuma':'Uptime Kuma','vaultwarden':'Vaultwarden','slskd':'Soulseek','invidious':'Invidious','pihole':'Pi-hole','prowlarr':'Prowlarr'}
services=[]
try:
    out=subprocess.check_output(['docker','ps','-a','--filter','label=com.docker.compose.project','--format','{{.Label "com.docker.compose.project"}} {{.Label "com.docker.compose.service"}}'],text=True,timeout=5,stderr=subprocess.DEVNULL)
    for line in out.splitlines():
        project,_,svc=line.partition(' ')
        if project=='jobbi-'+matches[0][0] and svc in mapping:services.append(mapping[svc])
except (OSError,subprocess.SubprocessError):pass
print(json.dumps({'hostname':socket.gethostname(),'release':matches[0][1],'services':sorted(set(services))}))
"""
def candidates():
    # A deliberately named literal alias is an operator-managed discovery allowlist.
    # No wildcard expansion, arbitrary hostnames, subnet scans or unknown devices.
    aliases=set()
    if CONFIG.is_file():
        for line in CONFIG.read_text().splitlines():
            try:parts=shlex.split(line,comments=True)
            except ValueError:continue
            if parts and parts[0].lower()=="host":aliases.update(x for x in parts[1:] if ALIAS.fullmatch(x))
    if INVENTORY.is_file():
        for line in INVENTORY.read_text().splitlines():
            value=line.split("#",1)[0].strip()
            if ALIAS.fullmatch(value):aliases.add(value)
    if len(aliases)>64:raise ValueError("Discovery inventory exceeds 64 aliases")
    return sorted(aliases)
def probe(alias):
    if not ALIAS.fullmatch(alias):return None
    args=["ssh","-o","BatchMode=yes","-o","StrictHostKeyChecking=yes","-o","ConnectTimeout=5","-o","ConnectionAttempts=1","-o","ClearAllForwardings=yes","-o","ForwardAgent=no","-o","PermitLocalCommand=no","-o","RequestTTY=no","-o","ControlMaster=no","-o","ControlPath=none",alias,"python3 -c "+shlex.quote(PROBE)]
    try:
        result=subprocess.run(args,stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=15,check=True)
        if len(result.stdout)>4096:return None
        r=json.loads(result.stdout)
        if set(r)!={"hostname","release","services"} or not isinstance(r["hostname"],str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]{0,252}",r["hostname"]) or not re.fullmatch(r"[a-f0-9]{40}",r["release"]):return None
        if not isinstance(r["services"],list) or any(s not in fleet.SERVICES for s in r["services"]):return None
        return r
    except (OSError,ValueError,TypeError,subprocess.SubprocessError):return None
def work():
    with fleet.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        # Exclusive process lock means any left-over running scan was interrupted.
        db.execute("UPDATE discovery_jobs SET state='failed',finished=?,detail='Previous host worker was interrupted.' WHERE state='running'",(discovery.now(),))
        job=db.execute("SELECT * FROM discovery_jobs WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
        if not job:return
        db.execute("UPDATE discovery_jobs SET state='running' WHERE id=?",(job["id"],))
    try:
        approved=candidates()
        with fleet.connect() as db:
            revoked={r[0] for r in db.execute("SELECT host FROM appliances WHERE consent=0")}
            revoked.update(r[0] for r in db.execute("SELECT discovered.alias FROM discovered JOIN appliances ON appliances.id=discovered.appliance WHERE appliances.consent=0"))
        approved=[a for a in approved if a not in revoked and (not job["target"] or a==job["target"])]
        if not approved:
            state="failed";detail="No approved aliases matched. Configure the host inventory and verify customer consent."
        else:
            with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
                results=list(zip(approved,pool.map(probe,approved)))
            found=[(a,r) for a,r in results if r is not None]
            with fleet.connect() as db:
                for a,r in found:
                    discovery.record(db,a,r)
                    # Existing manually registered aliases should not become duplicate drafts.
                    existing=db.execute("SELECT id FROM appliances WHERE host=? AND removed IS NULL ORDER BY id LIMIT 1",(a,)).fetchone()
                    if existing:db.execute("UPDATE discovered SET state='imported',appliance=? WHERE alias=? AND state='draft'",(existing[0],a))
            state="completed";detail=f"Checked {len(approved)} approved aliases; {len(found)} JobbiSoft appliances verified; {len(approved)-len(found)} unreachable, untrusted, or not identified."
    except (OSError,ValueError,sqlite3.Error):
        state="failed";detail="Host scan failed. Review local worker configuration."
    with fleet.connect() as db:db.execute("UPDATE discovery_jobs SET state=?,finished=?,detail=? WHERE id=?",(state,discovery.now(),detail,job["id"]))
def main():
    os.umask(0o077)
    if not fleet.ROOT.is_dir() or fleet.ROOT.is_symlink() or fleet.ROOT.stat().st_mode&0o077:raise SystemExit("Private data directory required")
    with (fleet.ROOT/"discovery.lock").open("a") as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        work()
if __name__=="__main__":main()
