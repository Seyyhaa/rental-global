#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "${BASH_SOURCE[0]}")/.."
unset IDENTITY_IMAGE FLEET_IMAGE BOOKING_IMAGE PAYMENTS_IMAGE MEDIA_IMAGE WEB_IMAGE
mkdir -p .release-state
exec 9>.release-state/lock
flock -w 120 9
state=.release-state/current.env
previous=.release-state/previous.env
target=releases.env
bootstrap=0
case "${1:-}" in
  --bootstrap) bootstrap=1 ;;
  --rollback) target="$previous" ;;
  "") ;;
  *) echo "Expected --bootstrap or --rollback" >&2; exit 1 ;;
esac
if [[ ! -f "$state" && "$bootstrap" == 0 ]]; then
  echo "Initialize a fresh host explicitly with --bootstrap" >&2
  exit 1
fi
selection="$target"
args=("$target")
if [[ -f "$state" ]]; then args+=("$state"); fi
plan=$(python3 ops/release.py changed "${args[@]}")
[[ -n "$plan" ]] || { echo "All requested digests are already deployed"; exit 0; }
mapfile -t changed <<< "$plan"
compose_file=(-f compose.yaml -f compose.edge.yaml)
if [[ "${MOTOKH_OBSERVABILITY:-0}" == 1 ]]; then compose_file+=(-f compose.observability.yaml); fi
compose() {
  docker compose --env-file .env --env-file "$selection" "${compose_file[@]}" "$@"
}

core=(identity fleet booking payments media web)
rollout=("${changed[@]}")
for service in "${changed[@]}"; do
  case "$service" in
    payments) rollout+=(payments-reconciliation) ;;
    booking)
      if [[ "${MOTOKH_EVENTS:-0}" == 1 ]]; then rollout+=(booking-publisher booking-notifications); fi ;;
    media) rollout+=(media-cleanup) ;;
  esac
done
image_id() {
  local id
  id=$(compose ps -q "$1")
  [[ -z "$id" ]] || docker inspect --format '{{.Image}}' "$id"
}

declare -A before
for service in "${core[@]}"; do before[$service]=$(image_id "$service"); done
restore_on_error() {
  local failure=$?
  trap - ERR
  if [[ -f "$state" ]]; then
    echo "Release failed. Restoring the previously recorded images." >&2
    selection="$state"
    compose up --no-deps -d --wait --wait-timeout 120 "${rollout[@]}" || true
  fi
  exit "$failure"
}
trap restore_on_error ERR
compose pull "${rollout[@]}"
if [[ "$bootstrap" == 1 ]]; then
  compose up -d --wait --wait-timeout 120 postgres
  if [[ "${MOTOKH_EVENTS:-0}" == 1 ]]; then compose --profile events up -d --wait --wait-timeout 180 kafka; fi
fi
for service in "${changed[@]}"; do
  if [[ "$service" != web ]]; then compose run -T --rm --no-deps "$service" alembic upgrade head; fi
done
compose up -d --no-deps --wait --wait-timeout 120 "${rollout[@]}"
if [[ "$bootstrap" == 1 ]]; then compose up -d --no-deps nginx; fi
public_origin=$(compose exec -T web printenv APP_ORIGIN)
bash ops/smoke.sh "$public_origin"
for service in "${core[@]}"; do
  after=$(image_id "$service")
  [[ -n "$after" ]]
  if [[ " ${changed[*]} " != *" $service "* ]]; then
    [[ "${before[$service]}" == "$after" ]]
  fi
  printf '%s %s -> %s\n' "$service" "${before[$service]:-none}" "$after"
done
printf '%s\n' "${changed[@]}" > .release-state/last-services
cp "$target" .release-state/next.env
if [[ -f "$state" ]]; then cp "$state" "$previous"; fi
mv .release-state/next.env "$state"
trap - ERR
