"""Bounded customer-approved maintenance requests; never a remote shell."""
import datetime as dt,hmac,re,secrets,json
import enrollment,ssh_support
SERVICES={'dashboard','frontend','backend','prowlarr','torrserver','navidrome','jobbi-music','immich-server','immich-machine-learning','nextcloud','vaultwarden','vikunja','uptime-kuma','slskd','invidious','invidious-companion','pihole'}
PACKAGE_TAG=re.compile(r'jobbi-home-v(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}')
GROUPS={'all','music','movies','photos','files','passwords','tasks','dns','monitor'}
OPERATIONS={'diagnostics','restart','check-updates','vendor-update','package-update','backup','host-status','host-verify','host-activate','host-prepare-rollback','service-events'}
def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS maintenance_requests(
        id TEXT PRIMARY KEY, agent TEXT NOT NULL, operation TEXT NOT NULL,
        target TEXT NOT NULL, created TEXT NOT NULL, expires TEXT NOT NULL,
        state TEXT NOT NULL, updated TEXT NOT NULL, result TEXT)""")
    if 'available' not in {row[1] for row in db.execute('PRAGMA table_info(maintenance_requests)')}:
        db.execute('ALTER TABLE maintenance_requests ADD COLUMN available TEXT')
    db.execute('CREATE INDEX IF NOT EXISTS maintenance_agent ON maintenance_requests(agent,created)')
def validate(op,target):
    if not isinstance(op,str) or not isinstance(target,str) or op not in OPERATIONS:raise ValueError('Unsupported maintenance request')
    if op in ('restart','service-events') and target in SERVICES:return
    if op in ('host-verify','host-activate','host-prepare-rollback') and re.fullmatch('[0-9a-f]{40}',target):return
    if op=='package-update' and PACKAGE_TAG.fullmatch(target):return
    if op=='vendor-update' and target in GROUPS:return
    if op not in ('restart','vendor-update','package-update','service-events','host-verify','host-activate','host-prepare-rollback') and target=='':return
    raise ValueError('Unsupported maintenance target')
def expire(db,agent):
    now=enrollment.now().isoformat()
    db.execute("UPDATE maintenance_requests SET state='expired',updated=? WHERE agent=? AND state='pending' AND expires<=?",(now,agent,now))
    # A claimed operation might have run even if its result was lost. Never retry it.
    db.execute("UPDATE maintenance_requests SET state='unknown',updated=? WHERE agent=? AND state='claimed' AND updated<=?",(now,agent,(enrollment.now()-dt.timedelta(hours=6)).isoformat()))
def queue(db,rid,op,target,scheduled=None):
    validate(op,target)
    row=db.execute('SELECT id FROM fleet_agents WHERE appliance=?',(rid,)).fetchone()
    if not row:raise ValueError('Enroll appliance first')
    agent=row['id'];ssh_support.eligible(db,agent);expire(db,agent)
    if db.execute("SELECT 1 FROM maintenance_requests WHERE agent=? AND state IN ('pending','claimed')",(agent,)).fetchone():raise ValueError('Resolve outstanding request first')
    now=enrollment.now()
    available=now
    if scheduled:
        if not isinstance(scheduled,str) or not re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}',scheduled):
            raise ValueError('Use a scheduled UTC time')
        available=dt.datetime.fromisoformat(scheduled).replace(tzinfo=dt.timezone.utc)
        if not now<available<=now+dt.timedelta(days=30):
            raise ValueError('Schedule within the next 30 days')
    ident=secrets.token_hex(16)
    db.execute('''INSERT INTO maintenance_requests(id,agent,operation,target,created,expires,state,updated,available)
                  VALUES(?,?,?,?,?,?,?,?,?)''',
               (ident,agent,op,target,now.isoformat(),(available+dt.timedelta(minutes=30)).isoformat(),
                'pending',now.isoformat(),available.isoformat()))
    return ident
def history(db,agent):
    expire(db,agent)
    return db.execute('SELECT * FROM maintenance_requests WHERE agent=? ORDER BY created DESC LIMIT 20',(agent,)).fetchall()
def authenticate(db,t,agent):
    if not enrollment.token(t) or not enrollment.ident(agent):raise ValueError('Invalid identity')
    row=ssh_support.eligible(db,agent)
    if not hmac.compare_digest(row['token_hash'],enrollment.digest(t)):raise ValueError('Not authorized')
def public(row):
    return {k:row[k] for k in ('id','operation','target','expires')}
def accept(db,t,q):
    if not isinstance(q,dict):raise ValueError('Invalid request')
    agent=q.get('agent');authenticate(db,t,agent);expire(db,agent)
    action=q.get('action')
    if action=='list' and set(q)=={'agent','action'}:
        row=db.execute("SELECT * FROM maintenance_requests WHERE agent=? AND state='pending' AND (available IS NULL OR available<=?) ORDER BY created LIMIT 1",(agent,enrollment.now().isoformat())).fetchone()
        return {'request':public(row) if row else None}
    if not enrollment.ident(q.get('id')):raise ValueError('Invalid request identity')
    row=db.execute('SELECT * FROM maintenance_requests WHERE id=? AND agent=?',(q['id'],agent)).fetchone()
    if not row:raise ValueError('Unknown request')
    if action in ('claim','reject') and set(q)=={'agent','action','id','operation','target'}:
        validate(q['operation'],q['target'])
        if row['state']!='pending' or (row['available'] and row['available']>enrollment.now().isoformat()) or any(q[k]!=row[k] for k in ('operation','target')):raise ValueError('Request changed or expired')
        db.execute('UPDATE maintenance_requests SET state=?,updated=? WHERE id=?',('claimed' if action=='claim' else 'rejected',enrollment.now().isoformat(),row['id']))
        return {'request':public(row)} if action=='claim' else {'ok':True}
    if action=='finish' and set(q)=={'agent','action','id','result'}:
        result=q['result']
        if not isinstance(result,dict) or set(result)!={'state','summary'} or result['state'] not in ('succeeded','failed') or not isinstance(result['summary'],str) or len(result['summary'])>160 or not re.fullmatch('[A-Za-z0-9 .,;:_-]+',result['summary']):raise ValueError('Invalid result')
        if row['state'] not in ('claimed','unknown'):raise ValueError('Not claimed')
        db.execute('UPDATE maintenance_requests SET state=?,updated=?,result=? WHERE id=?',(result['state'],enrollment.now().isoformat(),json.dumps(result),row['id']))
        return {'ok':True}
    raise ValueError('Unsupported request')
def cancel(db,rid,ident):
    if not enrollment.ident(ident):raise ValueError('Invalid request')
    cur=db.execute("UPDATE maintenance_requests SET state='cancelled',updated=? WHERE id=? AND state='pending' AND agent IN (SELECT id FROM fleet_agents WHERE appliance=?)",(enrollment.now().isoformat(),ident,rid))
    if cur.rowcount!=1:raise ValueError('Request is not pending')
