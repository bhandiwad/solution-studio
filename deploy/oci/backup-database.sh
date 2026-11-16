#!/bin/sh
set -eu
umask 077
cd /home/ubuntu/solution-studio/release
backup_dir=/home/ubuntu/solution-studio/backups/database
mkdir -p "$backup_dir"
backup_file="$backup_dir/ntt-studio-$(date -u +%Y%m%dT%H%M%SZ).dump"
docker compose exec -T ntt-postgres pg_dump -U ntt_owner -d ntt_studio -Fc > "$backup_file.partial"
docker compose exec -T ntt-postgres pg_restore --list < "$backup_file.partial" > /dev/null
mv "$backup_file.partial" "$backup_file"
sha256sum "$backup_file" > "$backup_file.sha256"
# Retain only backups produced by this script; never remove another application's files.
find "$backup_dir" -maxdepth 1 -type f -name 'ntt-studio-*.dump*' -mtime +7 -delete
