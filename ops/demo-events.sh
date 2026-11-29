#!/usr/bin/env bash
set -euo pipefail
compose=(docker compose --env-file .env --env-file releases.env -f compose.yaml -f compose.dev.yaml -f compose.test.yaml --profile demo --profile events)
query() { "${compose[@]}" exec -T postgres psql -U postgres -d booking_db -At -v ON_ERROR_STOP=1 -c "$1"; }
wait_for() {
  local sql="$1" target="$2"
  for delay in {1..60}; do
    [[ "$(query "$sql")" == "$target" ]] && return 0
    sleep 1
  done
  return 1
}
"${compose[@]}" stop booking-notifications
trap '"${compose[@]}" start booking-notifications' EXIT
booking=$(python3 - <<'PY'
import sys
sys.path.insert(0, "tests")
from test_stack import book, dates, expect, token
print(expect(book(token("renter"), dates()), 201)["id"])
PY
)
[[ "$booking" =~ ^[a-f0-9]{32}$ ]]
event=$(query "SELECT id FROM outbox WHERE payload->>'booking_id'='$booking' AND type='booking.confirmed'")
[[ "$event" =~ ^[a-f0-9]{32}$ ]]
wait_for "SELECT count(*) FROM outbox WHERE id='$event' AND published_at IS NOT NULL" 1
wait_for "SELECT count(*) FROM delivery WHERE event_id='$event'" 0
"${compose[@]}" start booking-notifications
wait_for "SELECT state FROM delivery WHERE event_id='$event'" sent
saved=$(query "SELECT updated_at FROM delivery WHERE event_id='$event'")
query "SELECT payload FROM outbox WHERE id='$event'" | "${compose[@]}" exec -T kafka \
  /opt/kafka/bin/kafka-console-producer.sh --bootstrap-server kafka:9092 --topic motokh.booking.v1
for delay in {1..60}; do
  if "${compose[@]}" exec -T kafka /opt/kafka/bin/kafka-consumer-groups.sh \
    --bootstrap-server kafka:9092 --describe --group motokh-notifications-v1 | \
    awk '$2=="motokh.booking.v1" {seen=1; if ($6 != 0) lag=1} END {exit !(seen && !lag)}'; then
    [[ "$(query "SELECT updated_at FROM delivery WHERE event_id='$event'")" == "$saved" ]]
    printf 'Booking accepted during outage, event sent after restart, duplicate consumed once\n'
    trap - EXIT
    exit 0
  fi
  sleep 1
done
exit 1
