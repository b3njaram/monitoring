"""Create a synthetic enrolled appliance in the CI-only test database."""
import os
import pathlib
import fleet
import enrollment
import device_health

if __name__=="__main__":
    if os.environ.get("GITHUB_ACTIONS")!="true" or fleet.ROOT!=pathlib.Path("/tmp/jobbi-fleet-ci"):
        raise SystemExit("Disposable CI fixture only")
    agent="a"*32
    report=dict(schema=1,kind="jobbi-health-share",appliance_id=agent,at=device_health.now().isoformat(),release="c"*40,free_percent=65,temperature_c=40,alerts=0,backup="verified",raid="healthy",updates="current")
    data=dict(client="Maintenance fixture",location="Test",sold=device_health.now().date().isoformat(),support="6",warranty="12",ssh_port="22",ssh_user="support",consent="yes",host="jobbi-client-fixture")
    with fleet.connect() as db:
        enrollment.enroll(db,enrollment.invite(db),dict(id=agent,token="b"*43,hostname="fixture",services=["Jobbi Music"],report=report,consent=True),fleet.SERVICES)
        values=fleet.parse_record({k:[v] for k,v in data.items()})
        rid=db.execute("INSERT INTO appliances(client,location,sold,support,warranty,host,ssh_user,ssh_port,key_alias,services,release,serial,contact,notes,consent,last_backup,updated) VALUES("+",".join("?" for _ in values)+")",values).lastrowid
        enrollment.attach(db,"agent-"+agent,rid)
        db.execute("UPDATE discovered SET state='imported',appliance=? WHERE alias=?",(rid,"agent-"+agent))
    print(rid)
