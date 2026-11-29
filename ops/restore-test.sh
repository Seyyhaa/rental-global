#!/usr/bin/env bash
set -euo pipefail
archive="${1:?Usage: ops/restore-test.sh /path/to/booking_db.dump}"
compose=(docker compose --env-file .env --env-file releases.env -f compose.yaml)
db="booking_restore_${RANDOM}_$$"
"${compose[@]}" exec -T postgres createdb -U postgres "$db"
trap '"${compose[@]}" exec -T postgres dropdb -U postgres "$db"' EXIT
"${compose[@]}" exec -T postgres pg_restore -U postgres -d "$db" --exit-on-error < "$archive"
"${compose[@]}" exec -T postgres psql -U postgres -d "$db" -v ON_ERROR_STOP=1 \
  -c 'SELECT version_num FROM alembic_version;' -c 'SELECT count(*) AS bookings FROM reservations;' \
  -c "SELECT conname FROM pg_constraint WHERE conrelid='calendar'::regclass AND contype='x';"
