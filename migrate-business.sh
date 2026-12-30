#!/usr/bin/env bash
# Run in the existing Fleet compose project, after building the new fleet image.
set -euo pipefail
umask 077
source_db="${1:-$HOME/.local/share/jobbi-business/cash.sqlite3}"
if systemctl --user is-active --quiet jobbi-business.service; then
  echo "Stop jobbi-business.service before taking its ledger snapshot." >&2
  exit 1
fi
if [[ "$source_db" != --no-legacy && ! -f "$source_db" ]]; then
  echo "Legacy ledger not found: $source_db" >&2
  echo "Pass the actual SQLite path, or --no-legacy ONLY if there are no records to import." >&2
  exit 1
fi
container="$(docker compose ps -a -q fleet)"
[[ -n "$container" ]] || { echo "Existing Fleet container not found." >&2; exit 1; }
data="$(docker inspect --format '{{range .Mounts}}{{if eq .Destination "/data"}}{{.Source}}{{end}}{{end}}' "$container")"
[[ -n "$data" && -f "$data/fleet.sqlite3" ]] || { echo "Fleet database not found." >&2; exit 1; }
backup_root="$HOME/.local/share/jobbi-business/operations-backups"
mkdir -p -m 700 "$backup_root"
backup="$(mktemp -d "$backup_root/$(date +%Y%m%d-%H%M%S)-XXXXXX")"
was_running="$(docker inspect --format '{{.State.Running}}' "$container")"
restore_service() {
  if [[ "$was_running" == true ]]; then docker compose start fleet >&2 || true; fi
}
trap restore_service EXIT
docker compose stop fleet
python3 - "$data/fleet.sqlite3" "$backup/fleet.sqlite3" "$source_db" "$backup/business.sqlite3" <<'PY'
import sqlite3, sys
from pathlib import Path
from contextlib import closing
for source,dest in [(sys.argv[1],sys.argv[2]),(sys.argv[3],sys.argv[4])]:
    if source=="--no-legacy":continue
    path=Path(source).resolve(strict=True)
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True,timeout=30)) as src, closing(sqlite3.connect(dest)) as dst:
        src.backup(dst)
        if dst.execute("PRAGMA quick_check").fetchone()[0]!="ok":raise RuntimeError("Backup integrity check failed")
PY
echo "Verified database backups: $backup"
if [[ "$source_db" != --no-legacy ]]; then
  docker compose run --rm --no-deps -T fleet python /app/ops_import.py < "$backup/business.sqlite3"
fi
# Keep Fleet stopped until compose replaces it; never delete original records.
trap - EXIT
echo "Migration completed. Start Operations with: docker compose up -d --wait fleet"
