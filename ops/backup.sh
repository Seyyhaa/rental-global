#!/usr/bin/env bash
set -euo pipefail
umask 077
base="${1:?Usage: ops/backup.sh /path/to/backup-root}"
path="$base/$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$path"
compose=(docker compose --env-file .env --env-file releases.env -f compose.yaml)
for service in identity fleet booking payments media; do
  "${compose[@]}" exec -T postgres pg_dump -U postgres -Fc "${service}_db" > "$path/${service}_db.dump"
  "${compose[@]}" exec -T postgres pg_restore -l < "$path/${service}_db.dump" > /dev/null
done
(cd "$path" && sha256sum ./*.dump > SHA256SUMS)
printf '%s\n' "$path"
