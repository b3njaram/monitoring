"""Owner-approved public-key exchange; never starts an appliance tunnel."""
import json, secrets, re, datetime as dt
import enrollment, ssh_support
from provision_relay import validate_prepare

def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS guided_ssh(
        agent TEXT PRIMARY KEY, request TEXT NOT NULL, phase TEXT NOT NULL,
        prepared TEXT, assignment TEXT, local_key INTEGER NOT NULL DEFAULT 0,
        message TEXT NOT NULL DEFAULT '', test TEXT NOT NULL DEFAULT '',
        updated TEXT NOT NULL)""")

def row(db,agent):
    return db.execute('SELECT * FROM guided_ssh WHERE agent=?',(agent,)).fetchone()

def touch(db,agent,**values):
    values['updated']=enrollment.now().isoformat()
    db.execute('UPDATE guided_ssh SET '+','.join(k+'=?' for k in values)+' WHERE agent=?',(*values.values(),agent))

def queue(db,rid):
    found=db.execute('SELECT id FROM fleet_agents WHERE appliance=?',(rid,)).fetchone()
    if not found:raise ValueError('Enroll appliance first')
    agent=found['id'];ssh_support.eligible(db,agent)
    if not ssh_support.settings():raise ValueError('Configure the relay first')
    if ssh_support.active(db,agent):raise ValueError('Ask the owner to end the current SSH session before setup')
    old=row(db,agent)
    if old and old['phase'] not in ('denied',):
        # Retrying the same job never rotates keys or creates a new assignment.
        if old['phase']=='prepared':touch(db,agent,message='')
        return
    db.execute('INSERT OR REPLACE INTO guided_ssh(agent,request,phase,updated) VALUES(?,?,?,?)',
               (agent,secrets.token_hex(16),'requested',enrollment.now().isoformat()))

def public(r):
    if not r:return {'phase':'none'}
    result={k:r[k] for k in ('request','phase','message')}
    if r['phase'] in ('assigned','configured') and r['assignment']:
        result['assignment']=json.loads(r['assignment'])
    return result

def accept(db,token,d):
    import hmac
    if not enrollment.token(token) or not isinstance(d,dict) or not enrollment.ident(d.get('agent')):raise ValueError('Invalid identity')
    agent=d['agent'];a=ssh_support.eligible(db,agent)
    if not hmac.compare_digest(a['token_hash'],enrollment.digest(token)):raise ValueError('Not authorized')
    r=row(db,agent);action=d.get('action')
    if action=='status' and set(d)=={'agent','action'}:return public(r)
    if not r or d.get('request')!=r['request']:raise ValueError('Setup request changed; refresh')
    if action=='prepare' and set(d)=={'agent','action','request','prepared'}:
        p=validate_prepare(d['prepared'])
        if p['agent']!=agent:raise ValueError('Wrong device')
        if r['phase']=='requested':touch(db,agent,phase='prepared',prepared=json.dumps(p,sort_keys=True),message='')
        elif r['phase'] not in ('prepared','assigned','configured') or json.loads(r['prepared'])!=p:raise ValueError('Setup already changed')
    elif action=='configured' and set(d)=={'agent','action','request'}:
        if r['phase'] not in ('assigned','configured'):raise ValueError('No assignment to acknowledge')
        touch(db,agent,phase='configured',message='')
    elif action=='deny' and set(d)=={'agent','action','request'}:
        if r['phase'] not in ('requested','prepared','assigned','denied'):raise ValueError('Already configured; use local revoke')
        touch(db,agent,phase='denied',message='Owner declined setup')
    else:raise ValueError('Invalid setup action')
    return public(row(db,agent))

def next_work(db):
    for r in db.execute("SELECT * FROM guided_ssh WHERE phase='prepared' AND message='' ORDER BY updated").fetchall():
        try:ssh_support.eligible(db,r['agent'])
        except ValueError:continue
        return {'agent':r['agent'],'request':r['request'],'prepared':json.loads(r['prepared']),
                'reserved':{str(x['forward_port']):x['agent'] for x in db.execute('SELECT agent,forward_port FROM ssh_assignments')}}
    return None

def complete(db,agent,request,assignment,local_key):
    r=row(db,agent)
    if not r or r['request']!=request or r['phase'] not in ('prepared','assigned'):raise ValueError('Setup no longer pending')
    a=ssh_support.eligible(db,agent)
    if assignment.get('agent')!=agent:raise ValueError('Wrong assignment')
    p=json.loads(r['prepared'])
    if any(assignment.get(k)!=p[k] for k in ('agent','relay_client_key','appliance_host_key')):raise ValueError('Prepared identity changed')
    if r['phase']=='assigned':
        if json.loads(r['assignment'])!=assignment:raise ValueError('Assignment changed')
        return
    existing=db.execute('SELECT * FROM ssh_assignments WHERE agent=?',(agent,)).fetchone()
    known=db.execute('SELECT * FROM ssh_provisioned WHERE agent=?',(agent,)).fetchone()
    if existing and (existing['forward_port']!=assignment['forward_port'] or existing['support_user']!=assignment['support_user']):
        raise ValueError('Existing Fleet assignment differs; review without changing active devices')
    if known and any(known[k]!=assignment[k] for k in ('jump_user','relay_host_key','appliance_host_key')):
        raise ValueError('Existing Fleet host keys differ; review existing assignment')
    quick=bool(db.execute('SELECT 1 FROM ssh_quick WHERE agent=?',(agent,)).fetchone())
    ssh_support.import_assignment(db,a['appliance'],assignment)
    if quick:db.execute('INSERT OR IGNORE INTO ssh_quick VALUES(?)',(agent,))
    touch(db,agent,phase='assigned',assignment=json.dumps(assignment,sort_keys=True),local_key=int(local_key is True),message='')

def failure(db,agent,request,message):
    r=row(db,agent)
    if r and r['request']==request and r['phase']=='prepared':
        touch(db,agent,message=message[:240])

def revoked(db,agent):
    return bool(db.execute('SELECT 1 FROM fleet_agents WHERE id=? AND revoked=1',(agent,)).fetchone())

def removed(db,agent):
    return bool(db.execute('SELECT 1 FROM fleet_agents f JOIN appliances a ON a.id=f.appliance WHERE f.id=? AND f.revoked=1 AND a.removed IS NOT NULL',(agent,)).fetchone())

def ask_test(db,rid):
    a=db.execute('SELECT id FROM fleet_agents WHERE appliance=?',(rid,)).fetchone()
    if not a:raise ValueError('Enroll first')
    agent=a['id'];r=row(db,agent)
    if not r or r['phase']!='configured' or not r['local_key'] or not ssh_support.active(db,agent) or ssh_support.active(db,agent)['mode']!='temporary':raise ValueError('Owner must start a temporary session first; existing manual keys require their original workstation')
    touch(db,agent,test='pending')

def next_test(db):
    for r in db.execute("SELECT * FROM guided_ssh WHERE test='pending' AND phase='configured'").fetchall():
        if not ssh_support.active(db,r['agent']) or ssh_support.active(db,r['agent'])['mode']!='temporary':
            touch(db,r['agent'],test='Owner session is not active; start it in Owner Tools.')
            continue
        # Consume before running. Worker interruption is not automatic permission to reconnect.
        touch(db,r['agent'],test='Test requested; if interrupted, click Test again.')
        return {'agent':r['agent'],'assignment':json.loads(r['assignment'])}
    return None

def admin_connection(db,agent,record=True):
    """Allow only local CLI access to a currently owner-authorized admin relay."""
    r=row(db,agent);active=ssh_support.active(db,agent)
    if not r or r['phase']!='configured' or not r['local_key'] or not active or active['mode']!='admin':
        raise ValueError('Administrator access not reported; ask owner to enable it once in Owner Tools')
    assignment=json.loads(r['assignment'])
    if assignment['forward_port']!=active['forward_port'] or assignment['support_user']!=active['support_user']:
        raise ValueError('Current assignment differs')
    if record:ssh_support.event(db,agent,'admin_connection_requested')
    return assignment
