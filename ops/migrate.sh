#!/usr/bin/env bash
set -euo pipefail
compose=(docker compose --env-file .env --env-file releases.env -f compose.yaml)
if [[ "${MOTOKH_SOURCE:-0}" == 1 ]]; then compose+=(-f compose.dev.yaml); fi
"${compose[@]}" up -d --wait postgres
for service in "$@"; do
  case "$service" in
    identity|fleet|booking|payments|media)
      "${compose[@]}" run --rm --no-deps "$service" alembic upgrade head ;;
    *) echo "Invalid service $service" >&2; exit 1 ;;
  esac
done
