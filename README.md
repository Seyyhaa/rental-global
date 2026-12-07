# MotoKh

MotoKh is a multi-tenant motorbike and bicycle rental platform for Cambodia. This repository holds the integration stack, release pins, observability configuration, integration tests and submission material.

## Source checkout

Place each independent Git repository next to the others. The integration repository does not need application sources when its release manifest contains published image digests.

| Checkout | Responsibility | Database |
|---|---|---|
| `../rental-identity` | Sessions, email, Google, tenant access and approvals | `identity_db` |
| `../rental-fleet` | Locations, branches, rates, vehicles and listing publication | `fleet_db` |
| `../rental-booking` | Calendar, holds, inspections, receipts and events | `booking_db` |
| `../rental-payments` | Cash, checkout, ledger and reconciliation | `payments_db` |
| `../rental-media` | Upload rules, quotas, object metadata and signed reads | `media_db` |
| `../rental-web` | Next.js marketplace and dashboards | — |
| `rental-global` | Compose, releases, observability and acceptance | — |

## Local Compose

Use Docker Engine or Docker Desktop with Compose v2. Use Bash on Linux or Git Bash on Windows.

Use the [environment setup guide](docs/environment.md) for the settings each service needs. Create `.env` from the template if one does not already exist.

```bash
test -f .env || cp .env.example .env
dc=(docker compose --env-file .env --env-file releases.env -f compose.yaml -f compose.dev.yaml --profile demo)
"${dc[@]}" build identity fleet booking payments media web
MOTOKH_SOURCE=1 bash ops/migrate.sh identity fleet booking payments media
"${dc[@]}" run --rm --no-deps identity python -m app.seed
"${dc[@]}" run --rm --no-deps fleet python -m app.seed
"${dc[@]}" up -d --wait
```

Open http://localhost:3000. Mailpit is available at http://localhost:8025. Demo accounts are `renter@example.test`, `owner@example.test` for Mekong Moto, `other@example.test` for Other Rentals, and `admin@example.test`. The shared fixture password is `MotoKh-demo-2026`. These accounts and the fake KHQR gateway are enabled by the sample's `DEMO_MODE=true`. Add `--profile events` to start Kafka and the Booking workers.

Refresh locations from the official portal after seeding, or omit seeding for an empty catalog:

```bash
"${dc[@]}" run --rm --no-deps fleet python -m app.dataef --source-date 2026-09-24
```

Cloud and lecturer installation use the same service names and migrations from the published images. After authorizing and populating the six digest pins in `releases.env`, pull the images and run `bash ops/migrate.sh identity fleet booking payments media`. Start Compose with `compose.yaml` and its appropriate edge/observability overlays. Follow the [operations runbook](docs/operations.md) for the first production release.

## Verification

- `bash ops/start-ci.sh` builds and starts the synthetic acceptance stack, exposes its private test ports on loopback, and enables Kafka. The cross-repository GitHub workflow runs REST, event and Playwright acceptance.
- With a disposable PostgreSQL instance and the five independent database URLs exported, install the requirements locks and run `python ops/native.py --demo`. In the web repository set `SESSION_SECURE=false`, install with `npm ci`, and run `npm run dev`. The native runner uses the same migrations and services as Compose.
- See [architecture and access matrix](docs/architecture.md), [operations](docs/operations.md), [10-minute demo](docs/demo.md) and the [submission report](docs/MotoKh_Report.pdf). Operational results and external verification gaps appear in the report.
