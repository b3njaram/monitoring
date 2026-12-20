"""Support metadata only. Fleet never starts a tunnel or runs a shell."""
import datetime as dt, hmac, os, re, shlex, sqlite3
import enrollment
from provision_relay import key
def transport():
    value=os.environ.get('JOBBI_SSH_RELAY_TRANSPORT','direct')
    if value not in ('direct','cloudflare'):raise ValueError('Invalid relay transport')
    return value
def settings():
    host=os.environ.get('JOBBI_SSH_RELAY_HOST','')
    user=os.environ.get('JOBBI_SSH_JUMP_USER','')
    port=os.environ.get('JOBBI_SSH_RELAY_PORT','22')
    if not re.fullmatch(r'[a-z0-9][a-z0-9.-]{1,250}',host) or '..' in host or (user and (not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}',user) or user=='root')) or not port.isdigit() or not 1<=int(port)<=65535:return None
    transport()
    return host,user,int(port)
def schema(db):
    db.execute('CREATE TABLE IF NOT EXISTS ssh_assignments (agent TEXT PRIMARY KEY, forward_port INTEGER UNIQUE NOT NULL, support_user TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS ssh_sessions (agent TEXT PRIMARY KEY, expires TEXT NOT NULL, received TEXT NOT NULL)')
    if 'mode' not in {r[1] for r in db.execute('PRAGMA table_info(ssh_sessions)')}:
        try:db.execute("ALTER TABLE ssh_sessions ADD COLUMN mode TEXT NOT NULL DEFAULT 'temporary'")
        except sqlite3.OperationalError:
            if 'mode' not in {r[1] for r in db.execute('PRAGMA table_info(ssh_sessions)')}:raise
    db.execute('CREATE TABLE IF NOT EXISTS ssh_provisioned (agent TEXT PRIMARY KEY, jump_user TEXT NOT NULL, relay_host_key TEXT NOT NULL, appliance_host_key TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS ssh_quick (agent TEXT PRIMARY KEY)')
    db.execute('CREATE TABLE IF NOT EXISTS ssh_events (id INTEGER PRIMARY KEY, agent TEXT NOT NULL, event TEXT NOT NULL, at TEXT NOT NULL)')
def event(db,agent,kind):
    db.execute('INSERT INTO ssh_events(agent,event,at) VALUES(?,?,?)',(agent,kind,enrollment.now().isoformat()))
def release_removed_assignment(db,agent):
    # This is only Fleet's local metadata. Relay keys/listeners are managed
    # independently by the dedicated relay administrator and are not touched.
    if not db.execute('SELECT 1 FROM fleet_agents f JOIN appliances a ON a.id=f.appliance WHERE f.id=? AND f.revoked=1 AND a.removed IS NOT NULL',(agent,)).fetchone():
        raise ValueError('Cannot release an active appliance assignment')
    for table in ('ssh_sessions','ssh_provisioned','ssh_quick'):
        db.execute('DELETE FROM '+table+' WHERE agent=?',(agent,))
    if db.execute('DELETE FROM ssh_assignments WHERE agent=?',(agent,)).rowcount:
        event(db,agent,'removed_assignment_released')
def eligible(db,agent):
    r=db.execute('SELECT f.*,a.consent,a.removed FROM fleet_agents f JOIN appliances a ON f.appliance=a.id WHERE f.id=?',(agent,)).fetchone()
    if not r or r['revoked'] or not r['consent'] or r['removed'] is not None or dt.datetime.fromisoformat(r['expires'])<=enrollment.now():raise ValueError('Appliance not authorized')
    return r
def assign(db,rid,port,user):
    if not settings() or type(port) is not int or not 20000<=port<=59999 or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}',user) or user=='root':raise ValueError('Invalid SSH assignment')
    row=db.execute('SELECT id FROM fleet_agents WHERE appliance=?',(rid,)).fetchone()
    if not row:raise ValueError('Enroll appliance first')
    agent=row['id'];eligible(db,agent)
    if active(db,agent):raise ValueError('End current support session before changing assignment')
    db.execute('INSERT INTO ssh_assignments(agent,forward_port,support_user) VALUES(?,?,?) ON CONFLICT(agent) DO UPDATE SET forward_port=excluded.forward_port,support_user=excluded.support_user',(agent,port,user))
    db.execute('DELETE FROM ssh_provisioned WHERE agent=?',(agent,))
    db.execute('DELETE FROM ssh_quick WHERE agent=?',(agent,))
    event(db,agent,'assignment_saved')
def import_assignment(db,rid,d):
    cfg=settings()
    required={'schema','agent','relay','relay_port','forward_port','relay_user','jump_user','support_user','relay_host_key','relay_client_key','appliance_host_key','technician_key'}
    if not cfg or not isinstance(d,dict) or set(d) not in (required,required|{'transport'}) or d.get('transport','direct')!=transport() or d['schema']!=1 or not enrollment.ident(d['agent']):raise ValueError('Invalid public relay assignment')
    agent=d['agent']
    row=eligible(db,agent)
    if row['appliance']!=rid or d['relay']!=cfg[0] or d['relay_port']!=cfg[2] or d['relay_user']!='jbr_'+agent[:24] or d['jump_user']!='jbj_'+agent[:24] or d['support_user']!='jobbi-support':raise ValueError('Assignment scope mismatch')
    for field in ('relay_host_key','relay_client_key','appliance_host_key','technician_key'):key(d[field])
    assign(db,rid,d['forward_port'],d['support_user'])
    db.execute('INSERT INTO ssh_provisioned VALUES(?,?,?,?)',(agent,d['jump_user'],key(d['relay_host_key']),key(d['appliance_host_key'])))
    event(db,agent,'provisioned_assignment_imported')
def known_hosts(db,agent):
    row=db.execute('SELECT * FROM ssh_provisioned WHERE agent=?',(agent,)).fetchone()
    cfg=settings()
    if not row or not cfg:return None
    relay=cfg[0] if cfg[2]==22 else '['+cfg[0]+']:'+str(cfg[2])
    return relay+' '+row['relay_host_key']+'\njobbi-support-'+agent+' '+row['appliance_host_key']
def accept(db,t,data):
    if not enrollment.token(t) or not isinstance(data,dict) or not enrollment.ident(data.get('id')):raise ValueError('Invalid support request')
    agent=data['id']
    row=db.execute('SELECT token_hash FROM fleet_agents WHERE id=?',(agent,)).fetchone()
    if not row or not hmac.compare_digest(row['token_hash'],enrollment.digest(t)):raise ValueError('Not authorized')
    if data=={'id':agent,'state':'closed'}:
        db.execute('DELETE FROM ssh_sessions WHERE agent=?',(agent,));event(db,agent,'customer_closed');return
    required={'id','state','relay','relay_port','forward_port','support_user','expires'}
    mode=data.get('mode','temporary')
    if set(data) not in (required,required|{'mode'}) or data['state']!='active' or mode not in ('temporary','admin'):raise ValueError('Invalid support report')
    enrollment_row=eligible(db,agent);cfg=settings()
    a=db.execute('SELECT * FROM ssh_assignments WHERE agent=?',(agent,)).fetchone()
    if not cfg or not a or data['relay']!=cfg[0] or type(data['relay_port']) is not int or data['relay_port']!=cfg[2] or type(data['forward_port']) is not int or data['forward_port']!=a['forward_port'] or data['support_user']!=a['support_user']:raise ValueError('Relay assignment mismatch')
    exp=dt.datetime.fromisoformat(data['expires']);now=enrollment.now()
    if exp.tzinfo is None or not now<exp<=now+dt.timedelta(minutes=61):raise ValueError('Invalid session expiration')
    if mode=='admin' and (transport()!='cloudflare' or a['support_user']!='jobbi-support' or not db.execute('SELECT 1 FROM ssh_provisioned WHERE agent=?',(agent,)).fetchone() or exp>now+dt.timedelta(minutes=9)):raise ValueError('Invalid administrator presence report')
    # Keep a currently authorized standing appliance enrolled while its
    # authenticated relay is online. Never renew expired or revoked agents.
    if mode=='admin' and dt.datetime.fromisoformat(enrollment_row['expires'])<now+dt.timedelta(days=30):
        db.execute('UPDATE fleet_agents SET expires=? WHERE id=?',((now+dt.timedelta(days=365)).isoformat(),agent))
    previous=active(db,agent)
    db.execute('INSERT INTO ssh_sessions(agent,expires,received,mode) VALUES(?,?,?,?) ON CONFLICT(agent) DO UPDATE SET expires=excluded.expires,received=excluded.received,mode=excluded.mode',(agent,exp.isoformat(),now.isoformat(),mode))
    if not previous or previous['mode']!=mode:event(db,agent,'admin_access_reported' if mode=='admin' else 'customer_session_reported')
def active(db,agent):
    try:eligible(db,agent)
    except ValueError:return None
    row=db.execute('SELECT s.*,a.forward_port,a.support_user FROM ssh_sessions s JOIN ssh_assignments a ON s.agent=a.agent WHERE s.agent=?',(agent,)).fetchone()
    return row if row and dt.datetime.fromisoformat(row['expires'])>enrollment.now() else None
def command(db,agent):
    cfg=settings();r=active(db,agent)
    if not cfg or not r:return None
    host,user,port=cfg
    assigned=db.execute('SELECT jump_user FROM ssh_provisioned WHERE agent=?',(agent,)).fetchone()
    if assigned:user=assigned['jump_user']
    if not user:return None
    # Strict host-key checking for both relay and appliance; verified keys are
    # installed on the technician workstation, never inside the Fleet container.
    if not assigned and transport()=='cloudflare':return None
    if not assigned:return shlex.join(['ssh','-o','StrictHostKeyChecking=yes','-o','HostKeyAlias=jobbi-support-'+agent,'-o','ForwardAgent=no','-J',f'{user}@{host}:{port}','-p',str(r['forward_port']),r['support_user']+'@127.0.0.1'])
    # The outer SSH expands %h/%p for the appliance. Use the validated literal relay hostname in the inner Cloudflare command.
    inner=['ssh','-o','StrictHostKeyChecking=yes','-o','ForwardAgent=no','-o','BatchMode=yes']
    if transport()=='cloudflare':inner+=['-o','ProxyCommand=cloudflared access ssh --hostname '+host]
    proxy=shlex.join([*inner,'-W','%h:%p','-p',str(port),user+'@'+host])
    return shlex.join(['ssh','-o','StrictHostKeyChecking=yes','-o','HostKeyAlias=jobbi-support-'+agent,'-o','ForwardAgent=no','-o','ProxyCommand='+proxy,'-p',str(r['forward_port']),r['support_user']+'@127.0.0.1'])


