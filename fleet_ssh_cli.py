#!/usr/bin/env python3
"""Local operator-only CLI; run inside the private Fleet container.
No network endpoint and no privileged operations. Read public assignment on stdin.
"""
import argparse, json, sys
import fleet, ssh_support


def apply(agent, assignment=None):
    with fleet.connect() as db:
        db.execute('BEGIN IMMEDIATE')
        row=ssh_support.eligible(db,agent)
        settings=ssh_support.settings()
        if not settings:
            raise ValueError('Configure the Fleet relay first')
        if ssh_support.active(db,agent):
            raise ValueError('End current support session before provisioning')
        if assignment is not None:
            if assignment.get('agent') != agent:
                raise ValueError('Wrong appliance')
            ssh_support.import_assignment(db,row['appliance'],assignment)
            db.execute('INSERT OR IGNORE INTO ssh_quick(agent) VALUES(?)',(agent,))
        return {'agent':agent,'appliance':row['appliance'],'relay':settings[0],
                'relay_port':settings[2],'transport':ssh_support.transport(),
                'imported':assignment is not None}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['check','import'])
    parser.add_argument('agent')
    args=parser.parse_args()
    try:
        if not fleet.enrollment.ident(args.agent):
            raise ValueError('Invalid agent identity')
        raw=sys.stdin.buffer.read(16385) if args.action=='import' else None
        if raw is not None and len(raw)>16384:
            raise ValueError('Public assignment too large')
        assignment=json.loads(raw) if raw is not None else None
        if raw is not None and not isinstance(assignment,dict):
            raise ValueError('Invalid public assignment')
        print(json.dumps(apply(args.agent,assignment)))
    except (OSError,ValueError,KeyError,TypeError) as e:
        sys.exit('Fleet SSH enrollment refused: '+str(e))


if __name__=='__main__':
    main()
