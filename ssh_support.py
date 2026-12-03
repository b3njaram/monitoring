"""Support metadata only. Fleet never starts a tunnel or runs a shell."""
import datetime as dt, hmac, os, re, shlex
import enrollment
def settings():
    host=os.environ.get('JOBBI_SSH_RELAY_HOST','')
    user=os.environ.get('JOBBI_SSH_JUMP_USER','')
    port=os.environ.get('JOBBI_SSH_RELAY_PORT','22')
    if not re.fullmatch(r'[a-z0-9][a-z0-9.-]{1,250}',host) or '..' in host or not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}',user) or user=='root' or not port.isdigit() or not 1<=int(port)<=65535:return None
    return host,user,int(port)
def schema(db):
    db.execute('CREATE TABLE IF NOT EXISTS ssh_assignments (agent TEXT PRIMARY KEY, forward_port INTEGER UNIQUE NOT NULL, support_user TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS ssh_sessions (agent TEXT PRIMARY KEY, expires TEXT NOT NULL, received TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS ssh_events (id INTEGER PRIMARY KEY, agent TEXT NOT NULL, event TEXT NOT NULL, at TEXT NOT NULL)')
def event(db,agent,kind):
    db.execute('INSERT INTO ssh_events(agent,event,at) VALUES(?,?,?)',(agent,kind,enrollment.now().isoformat()))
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
    event(db,agent,'assignment_saved')
def accept(db,t,data):
    if not enrollment.token(t) or not isinstance(data,dict) or not enrollment.ident(data.get('id')):raise ValueError('Invalid support request')
    agent=data['id']
    row=db.execute('SELECT token_hash FROM fleet_agents WHERE id=?',(agent,)).fetchone()
    if not row or not hmac.compare_digest(row['token_hash'],enrollment.digest(t)):raise ValueError('Not authorized')
    if data=={'id':agent,'state':'closed'}:
        db.execute('DELETE FROM ssh_sessions WHERE agent=?',(agent,));event(db,agent,'customer_closed');return
    if set(data)!={'id','state','relay','relay_port','forward_port','support_user','expires'} or data['state']!='active':raise ValueError('Invalid support report')
    eligible(db,agent);cfg=settings()
    a=db.execute('SELECT * FROM ssh_assignments WHERE agent=?',(agent,)).fetchone()
    if not cfg or not a or data['relay']!=cfg[0] or type(data['relay_port']) is not int or data['relay_port']!=cfg[2] or type(data['forward_port']) is not int or data['forward_port']!=a['forward_port'] or data['support_user']!=a['support_user']:raise ValueError('Relay assignment mismatch')
    exp=dt.datetime.fromisoformat(data['expires']);now=enrollment.now()
    if exp.tzinfo is None or not now<exp<=now+dt.timedelta(minutes=61):raise ValueError('Invalid session expiration')
    db.execute('INSERT INTO ssh_sessions(agent,expires,received) VALUES(?,?,?) ON CONFLICT(agent) DO UPDATE SET expires=excluded.expires,received=excluded.received',(agent,exp.isoformat(),now.isoformat()))
    event(db,agent,'customer_session_reported')
def active(db,agent):
    try:eligible(db,agent)
    except ValueError:return None
    row=db.execute('SELECT s.*,a.forward_port,a.support_user FROM ssh_sessions s JOIN ssh_assignments a ON s.agent=a.agent WHERE s.agent=?',(agent,)).fetchone()
    return row if row and dt.datetime.fromisoformat(row['expires'])>enrollment.now() else None
def command(db,agent):
    cfg=settings();r=active(db,agent)
    if not cfg or not r:return None
    host,user,port=cfg
    # Strict host-key checking for both relay and appliance; verified keys are
    # installed on the technician workstation, never inside the Fleet container.
    return shlex.join(['ssh','-o','StrictHostKeyChecking=yes','-o','HostKeyAlias=jobbi-support-'+agent,'-o','ForwardAgent=no','-J',f'{user}@{host}:{port}','-p',str(r['forward_port']),r['support_user']+'@127.0.0.1'])
