#!/bin/sh
# Daily pg_dump (custom format) into ./backups, keeping the newest $KEEP files.
# Restore: pg_restore --clean --if-exists -d vektor /backups/<file>.dump
set -eu
KEEP="${KEEP:-14}"
while true; do
  file="/backups/vektor-$(date -u +%Y%m%d-%H%M%S).dump"
  if pg_dump -Fc -f "$file.part"; then
    mv "$file.part" "$file"
    echo "backup ok: $file ($(du -h "$file" | cut -f1))"
    ls -1t /backups/vektor-*.dump 2>/dev/null | tail -n +"$((KEEP + 1))" | while read -r old; do rm -f -- "$old"; done
  else
    rm -f -- "$file.part"
    echo "backup FAILED" >&2
  fi
  sleep 86400
done
