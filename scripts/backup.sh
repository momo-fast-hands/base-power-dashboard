#!/usr/bin/env sh
# Save a copy of the history while the dashboard runs. Safe to run every night.
#   BACKUP_DIR  where to put it   (default ~/base-power-backups)
#   KEEP_DAYS   how long to keep  (default 30)
# The login is left out: signing in again takes a minute. See docs/OPERATIONS.md.
set -eu
umask 077
NAME=base-power-dashboard
DIR=${BACKUP_DIR:-$HOME/base-power-backups}
OUT=$DIR/base-power-$(date +%Y%m%d-%H%M%S).db.gz
mkdir -p "$DIR"
trap 'rm -f "$OUT.part"' EXIT

# SQLite's own backup, as copying the file while it is being written can spoil the copy.
docker exec -i "$NAME" python - > "$OUT.part" <<'PY'
import contextlib, gzip, os, sqlite3, sys, tempfile

from app.config import Config

# It may print which settings are in use, and that must not end up in the copy.
with contextlib.redirect_stdout(sys.stderr):
    source = os.path.join("/app", Config.load("/app/config/config.toml").database_path)
with tempfile.TemporaryDirectory() as folder:
    copy = os.path.join(folder, "copy.db")
    # Read-only, so a wrong path is an error and not a new, empty history.
    old, new = sqlite3.connect(f"file:{source}?mode=ro", uri=True, timeout=30), sqlite3.connect(copy)
    old.backup(new)
    if new.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        sys.exit("The copy is damaged, so it was not kept")
    readings = new.execute("SELECT COUNT(*) FROM readings").fetchone()[0]
    old.close()
    new.close()
    with open(copy, "rb") as stream:
        sys.stdout.buffer.write(gzip.compress(stream.read()))
print(f"{readings} readings saved", file=sys.stderr)
PY

gzip -t "$OUT.part"
mv "$OUT.part" "$OUT"
find "$DIR" -name 'base-power-*.db.gz' -mtime +"${KEEP_DAYS:-30}" -delete
echo "Backup: $OUT"
