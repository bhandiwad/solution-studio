#!/bin/sh
# Run on the NTT host with an application backup. Creates only a disposable DB.
set -eu
cd /home/ubuntu/solution-studio/release
archive=${1:?Supply the trusted NTT pg_dump archive to verify}
test -s "$archive"
restore_db="ntt_restore_$(date -u +%Y%m%d%H%M%S)_$$"
cleanup() { docker compose exec -T ntt-postgres dropdb -U ntt_owner --if-exists "$restore_db"; }
docker compose exec -T ntt-postgres createdb -U ntt_owner "$restore_db"
trap cleanup EXIT HUP INT TERM
started=$(date +%s)
docker compose exec -T ntt-postgres pg_restore -U ntt_owner -d "$restore_db" --exit-on-error < "$archive"
docker compose exec -T ntt-postgres psql -v ON_ERROR_STOP=1 -U ntt_owner -d "$restore_db" -c "SELECT count(*) AS opportunities FROM ntt_deals; SELECT count(*) AS releases FROM ntt_releases; SELECT max(version) AS domain_version FROM ntt_domain_migrations;"
printf 'Restore completed in %s seconds. No live database was replaced.\n' "$(( $(date +%s) - started ))"
