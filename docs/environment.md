# Environment setup

## Docker Compose

From `rental-global`, copy `.env.example` to `.env` if you need a fresh file. Compose reads this one file and passes the relevant settings to each container. Use the [local Compose commands](../README.md#local-compose) to build, migrate and start the stack. Set published image digests in `releases.env` for deployment.

- Choose separate values for `POSTGRES_PASSWORD` and each of the five `*_DB_PASSWORD` settings. Use URL-safe passwords such as random hex strings because Compose inserts the role passwords into connection URLs. For an existing PostgreSQL volume, use its current role passwords or rotate them in PostgreSQL and update the file together. The initialization script runs only when the volume is first created.
- Set `INTERNAL_KEY` once for the trusted backend network and choose a separate `MEDIA_SIGNING_KEY`.
- The local template uses `APP_ORIGIN=http://localhost:3000`, `SESSION_SECURE=false`, `DEMO_MODE=true`, `PAYWAY_MODE=fake`, Mailpit, and local object storage. Use your public HTTPS origin, `SESSION_SECURE=true`, and `DEMO_MODE=false` for deployment. Set the SMTP host and any required account credentials for email delivery. Set `APP_HOST` for the HTTPS proxy and `GRAFANA_ADMIN_PASSWORD` if you enable observability.

## Running services directly

Each application repository has its own `.env.example`. Copy it to `.env` in that checkout if the file is missing. For the five Python services, set `SERVICE_NAME`, `DATABASE_URL`, and the same `INTERNAL_KEY` in each file. Each `DATABASE_URL` must use the service's dedicated PostgreSQL role and database. Use the host and port of your PostgreSQL instance. If a password contains URL-reserved characters, percent-encode it in the URL.

| Service | Local port and database | Other settings |
| --- | --- | --- |
| Identity | 8001 · `identity_db` | `APP_ORIGIN` and `SMTP_*` for verification, password reset, and invitations. `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` enable Google sign-in. Register `APP_ORIGIN` plus `/api/google/callback` as the redirect URI. |
| Fleet | 8002 · `fleet_db` | `IDENTITY_URL`, `BOOKING_URL`, `MEDIA_URL`. Set `DEMO_MODE=true` to use fixture data. |
| Booking | 8003 · `booking_db` | `IDENTITY_URL`, `FLEET_URL`, `MEDIA_URL`, `PAYMENTS_URL`. `HOLD_SECONDS` defaults to 900. The optional workers use `KAFKA_BOOTSTRAP` and `KAFKA_TOPIC`. The notification worker also needs `APP_ORIGIN` and `SMTP_*`. |
| Payments | 8004 · `payments_db` | `IDENTITY_URL`, `BOOKING_URL`, and payment settings below. |
| Media | 8005 · `media_db` | `IDENTITY_URL`, `BOOKING_URL`, `FLEET_URL`, `MEDIA_SIGNING_KEY`. For local files use `STORAGE_BACKEND=local` and `OBJECT_DIR`. For Cloudflare set `STORAGE_BACKEND=r2` and fill in `R2_*` for the account, access credentials, and public and private buckets. `MEDIA_QUOTA_BYTES` defaults to 100 MiB per tenant. |
| Web | 3000 | `APP_ORIGIN`, `SESSION_SECURE`, and all five backend URLs. Next.js loads the file when you start Web. |

Use host URLs such as `http://localhost:8001` for standalone services. The Compose stack supplies its own container URLs. Python services and Alembic read process environment variables. In PowerShell, start a separate terminal in each Python checkout, load the file as literal `KEY=value` lines, and run that checkout's migration and startup commands. This example starts Payments after installing its locked dependencies.

```powershell
Get-Content .env | ForEach-Object {
    if ($_ -match '^([A-Z][A-Z0-9_]*)=(.*)$') {
        [Environment]::SetEnvironmentVariable($Matches[1], $Matches[2], 'Process')
    }
}
python -m alembic upgrade head
python -m uvicorn app.main:app --port 8004 --no-access-log
```

The bundled `ops/native.py` runner has its own startup interface. Supply `IDENTITY_DATABASE_URL`, `FLEET_DATABASE_URL`, `BOOKING_DATABASE_URL`, `PAYMENTS_DATABASE_URL`, and `MEDIA_DATABASE_URL` in the runner's environment before starting it. It assigns `DATABASE_URL` and service URLs to each child process. Its `--demo` flag also starts the local SMTP catcher on port 11025. Use a running SMTP server or mail catcher at the address in your `SMTP_*` settings when starting individual services.

## Payment choices

- For cash only, use `PAYWAY_MODE=disabled` and `KHQRPAY_MODE=disabled`. For local simulated QR payments, set `PAYWAY_MODE=fake` and `DEMO_MODE=true`.
- For KHQRPay, set `PAYWAY_MODE=disabled`, set `KHQRPAY_MODE=test` or `live`, and fill in `KHQRPAY_STORE_REF` with a stable label for your connected store and `KHQRPAY_TENANTS` with its shop IDs. For the two local shops use `KHQRPAY_TENANTS=demo-shop,other-shop`. Test mode also needs `DEMO_MODE=true`. In Compose set `KHQRPAY_SECRET_KEY` in the private Global `.env`. A standalone Payments service can instead use `KHQRPAY_SECRET_KEY_FILE` with a readable local file such as `../.motokh-local/khqrpay.key`. Start `python -m app.reconcile` in a separate Payments terminal with the same settings when running without Compose or the native runner.
- For direct ABA PayWay sandbox use `PAYWAY_MODE=sandbox`, `PAYWAY_MERCHANT_ID`, `PAYWAY_API_KEY`, and `PAYWAY_CALLBACK_ORIGIN`. Supply the RSA public key with `PAYWAY_RSA_PUBLIC_KEY_FILE` for standalone Payments or mount it using `PAYWAY_RSA_PUBLIC_KEY_FILE_HOST` with the Compose edge overlay.

To use the existing local key file for both shops with standalone Payments, set the following in `rental-payments/.env`. The path is relative to the Payments checkout and the key file must contain a valid live key for the connected store.

```dotenv
PAYWAY_MODE=disabled
KHQRPAY_MODE=live
KHQRPAY_STORE_REF=shared-aba
KHQRPAY_TENANTS=demo-shop,other-shop
KHQRPAY_SECRET_KEY=
KHQRPAY_SECRET_KEY_FILE=../.motokh-local/khqrpay.key
```

Keep passwords, keys, and populated `.env` files local. Commit changes to the placeholder `.env.example` files when configuration changes.
