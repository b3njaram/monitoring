"""Shared discovery queue. The web container never runs SSH."""
import datetime as dt, json, re
def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS discovery_jobs(
        id INTEGER PRIMARY KEY, state TEXT NOT NULL, target TEXT NOT NULL DEFAULT '',
        created TEXT NOT NULL, finished TEXT, detail TEXT NOT NULL DEFAULT '')""")
    db.execute("""CREATE TABLE IF NOT EXISTS discovered(
        alias TEXT PRIMARY KEY, hostname TEXT NOT NULL, release TEXT NOT NULL,
        services TEXT NOT NULL, seen TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'draft',
        appliance INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS registration_drafts(
        id INTEGER PRIMARY KEY, payload TEXT NOT NULL, updated TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS fleet_settings(
        key TEXT PRIMARY KEY, value TEXT NOT NULL)""")
def settings(db):
    d={"support":"6","warranty":"12"}
    d.update(dict(db.execute("SELECT key,value FROM fleet_settings")))
    return d
def request(db,target=""):
    if target and not re.fullmatch(r"jobbi-client-[a-zA-Z0-9][a-zA-Z0-9.-]{0,80}",target):raise ValueError("Not an approved discovery alias")
    # Acquire write lock before inspecting pending work.
    db.execute("BEGIN IMMEDIATE")
    if db.execute("SELECT 1 FROM discovery_jobs WHERE state IN ('queued','running')").fetchone():raise ValueError("A scan is already queued or running")
    db.execute("INSERT INTO discovery_jobs(state,target,created) VALUES('queued',?,?)",(target,now()))
def latest(db):
    return db.execute("SELECT * FROM discovery_jobs ORDER BY id DESC LIMIT 1").fetchone()
def record(db,alias,data):
    db.execute("""INSERT INTO discovered(alias,hostname,release,services,seen) VALUES(?,?,?,?,?)
        ON CONFLICT(alias) DO UPDATE SET hostname=excluded.hostname,release=excluded.release,
        services=excluded.services,seen=excluded.seen""",
        (alias,data["hostname"],data["release"],", ".join(data["services"]),now()))
