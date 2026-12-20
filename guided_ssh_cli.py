"""Fixed local worker interface, not a public HTTP endpoint."""
import json, sys
import fleet, guided_ssh as g, enrollment, ssh_support

def run(command,d):
    with fleet.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        if command=='next' and not d:return g.next_work(db)
        if command=='next-test' and not d:return g.next_test(db)
        agent=d.get('agent')
        if not enrollment.ident(agent):raise ValueError('Invalid agent')
        if command in ('admin-connect','admin-check') and set(d)=={'agent'}:return g.admin_connection(db,agent,record=command=='admin-connect')
        if command=='admin-exit' and set(d)=={'agent','result'} and d['result'] in ('completed','failed'):
            if not g.row(db,agent) and not g.removed(db,agent):raise ValueError('Unknown assignment')
            ssh_support.event(db,agent,'admin_connection_'+d['result']);return True
        if command=='removed' and set(d)=={'agent'}:return g.removed(db,agent)
        if command=='revoked' and set(d)=={'agent'}:return g.revoked(db,agent)
        if command=='complete' and set(d)=={'agent','request','assignment','local_key'}:
            g.complete(db,agent,d['request'],d['assignment'],d['local_key']);return True
        if command=='failure' and set(d)=={'agent','request','message'}:
            g.failure(db,agent,d['request'],d['message']);return True
        if command=='test-result' and set(d)=={'agent','result'}:
            r=g.row(db,agent)
            if r and r['phase']=='configured' and not g.removed(db,agent):
                g.touch(db,agent,test=d['result'][:160])
            return True
        raise ValueError('Invalid worker action')

if __name__=='__main__':
    try:
        raw=sys.stdin.buffer.read(131073)
        if len(raw)>131072:raise ValueError('Request too large')
        d=json.loads(raw or b'{}')
        print(json.dumps(run(sys.argv[1],d)))
    except (ValueError,KeyError,TypeError,IndexError) as e:sys.exit(str(e))
