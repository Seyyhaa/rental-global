#!/usr/bin/env bash
set -euo pipefail
cp .env.example .env
compose=(docker compose --env-file .env --env-file releases.env -f compose.yaml -f compose.dev.yaml -f compose.test.yaml --profile demo --profile events)
"${compose[@]}" build identity fleet booking payments media web
"${compose[@]}" up -d --wait postgres mailpit kafka
for service in identity fleet booking payments media; do
  "${compose[@]}" run -T --rm --no-deps "$service" alembic upgrade head
done
for service in identity fleet; do "${compose[@]}" run -T --rm --no-deps "$service" python -m app.seed; done
"${compose[@]}" up -d --wait --wait-timeout 200
bash ops/smoke.sh http://localhost:3000
