#!/usr/bin/env python3
"""Host-only adapter to the existing AIO sourcing CLI. No credentials in Fleet."""
import argparse, fcntl, json, os, shutil, subprocess
from pathlib import Path
import fleet, hardware

def sync(source,dest):
    dest.mkdir(mode=0o700,exist_ok=True)
    if dest.is_symlink():raise ValueError('Invalid report destination')
    if not source.is_dir() or source.is_symlink():return
    for p in sorted(source.iterdir(),reverse=True)[:100]:
        if not hardware.REPORT.fullmatch(p.name) or p.is_symlink() or not p.is_dir():continue
        src=p/'offers.json'
        if src.is_symlink() or not src.is_file() or src.stat().st_size>20_000_000:continue
        out=dest/p.name;out.mkdir(mode=0o700,exist_ok=True)
        if out.is_symlink():raise ValueError('Invalid report directory')
        existing=out/'offers.json'
        if existing.is_file() and not existing.is_symlink() and existing.stat().st_size==src.stat().st_size:continue
        temp=out/'.offers.tmp'
        if temp.exists() or temp.is_symlink():temp.unlink()
        with temp.open('xb') as f:f.write(src.read_bytes())
        os.replace(temp,out/'offers.json')
def main():
    p=argparse.ArgumentParser();p.add_argument('--aio',type=Path,required=True);args=p.parse_args()
    os.umask(0o077)
    if not fleet.ROOT.is_dir() or fleet.ROOT.is_symlink() or fleet.ROOT.stat().st_mode&0o077:raise SystemExit('Private Fleet directory required')
    source=Path.home()/'.local/share/jobbi-business/sourcing'
    python=Path.home()/'.local/share/jobbi-business/sourcing-venv/bin/python'
    script=args.aio.resolve()/'business/sourcing/search.py'
    with (fleet.ROOT/'hardware.lock').open('a') as lock:
        try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:return
        sync(source,fleet.ROOT/'sourcing')
        with fleet.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("UPDATE hardware_jobs SET state='failed',finished=?,detail='Previous worker interrupted' WHERE state='running'",(hardware.now(),))
            job=db.execute("SELECT * FROM hardware_jobs WHERE state='queued' ORDER BY id LIMIT 1").fetchone()
            if not job:return
            db.execute("UPDATE hardware_jobs SET state='running' WHERE id=?",(job['id'],))
        try:
            if job['profile'] not in hardware.PROFILES or job['markets'] not in ('US','MX','both') or job['target'] not in ('US','MX'):raise ValueError('Invalid job')
            if not python.is_file() or not script.is_file():raise ValueError('Install existing AIO sourcing environment')
            subprocess.run([str(python),str(script),'--profile',job['profile'],'--markets',job['markets'],'--target',job['target']],check=True,timeout=300,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
            sync(source,fleet.ROOT/'sourcing')
            state,detail='completed','Report imported; inspect provider coverage and screening.'
        except (OSError,ValueError,subprocess.SubprocessError):state,detail='failed','Review AIO sourcing setup and provider credentials on the host.'
        with fleet.connect() as db:db.execute("UPDATE hardware_jobs SET state=?,detail=?,finished=? WHERE id=?",(state,detail,hardware.now(),job['id']))
if __name__=='__main__':main()
