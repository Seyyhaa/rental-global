#!/usr/bin/env bash
set -euo pipefail
base="${1:?Usage: ops/smoke.sh https://app-host}"
python="${MOTOKH_PYTHON:-python3}"
curl -fsS --max-time 30 --retry 6 --retry-connrefused --retry-delay 2 "${base%/}/health" >/dev/null
for path in fleet/places fleet/listings; do
  curl -fsS --max-time 30 "${base%/}/api/$path" | "$python" -c 'import json,sys; assert isinstance(json.load(sys.stdin),list)'
done
for path in identity/me booking/bookings payments/bookings/deploy-probe; do
  code=$(curl -sS --max-time 30 -o /dev/null -w '%{http_code}' "${base%/}/api/$path")
  [[ "$code" == 401 ]]
done
printf 'MotoKh smoke test passed\n'
