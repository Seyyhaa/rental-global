# Architecture and access

The browser sends same-origin requests to Next.js. The route handler validates the configured origin on writes and exchanges an HTTP-only, SameSite session cookie for a bearer token. Identity stores a SHA-256 digest of the opaque session token. Passwords use scrypt with individual salts. Emails can verify mailbox control, reset a password or accept a shop invitation. Google sign-in uses a state token, browser-bound verifier, PKCE and nonce with Google's token verifier. Google accounts are keyed by their provider subject. Linking a matching email requires an authenticated existing session. Mailbox verification and shop approval are separate.

Services expose versioned REST routes. Private calls use the Compose network and an internal credential. The Web proxy does not expose internal paths and never receives that credential. In the course profile the backends trust a shared private-network credential. Database credentials remain unique. Harden the trust boundary with service-specific identities before deploying on an untrusted multi-host network.

```mermaid
flowchart LR
  Browser --> Web
  Web --> Identity
  Web --> Fleet
  Web --> Booking
  Web --> Payments
  Web --> Media
  Fleet --> Identity
  Fleet --> Booking
  Booking --> Fleet
  Booking --> Payments
  Payments --> Booking
  Booking --> Media
  Media --> Booking
  Media --> Fleet
  Media --> R2
  Booking --> Outbox
  Outbox --> Kafka
  Kafka --> Notifications
  Notifications --> SMTP
```

Each service has its own PostgreSQL database and owner role. Database access is via SQLAlchemy sessions, with PostgreSQL DDL tracked in Alembic. Listing price, terms, registration and branch details are copied into the booking snapshot. The calendar uses an exclusion constraint for half-open overlapping ranges, and Booking clears expired pending holds before a new block. An additional partial index allows one live pickup per unit. Cash bookings confirm at reservation. The ledger tracks cash, refunds, corrections and deposits separately from the Booking state. Damage assessments keep an outstanding balance until collected. Currency units are USD cents and whole KHR. Dates are UTC in the database and rendered in Asia/Phnom_Penh.

Media accepts JPEG, PNG and WebP. It validates decoded input and re-encodes it without retained metadata. It reserves byte and count quota using a tenant transaction lock before writing the object. Its pending manifest is retained on ambiguous writes. The maintenance process sweeps incomplete uploads after 30 minutes and unreferenced listing or evidence files after 24 hours, consulting Fleet or Booking before deletion. Inspection evidence has private, short-lived reads.

## Role matrix

| Action | Renter | Operations staff | Finance staff | Approved owner | Platform admin |
|---|---|---|---|---|---|
| Search and view published listings | Public | Public | Public | Public | Public |
| Read booking summary | Own | Shop | Shop | Shop | All |
| Book as another renter | — | Shop walk-in | — | Shop walk-in | — |
| Record pickup and return, read evidence | Read own | Shop | — | Shop | Read for disputes |
| Acknowledge inspection or dispute | Own | — | — | — | Resolve disputes |
| Enter cash receipts | — | Shop | Shop | Shop | — |
| Record refunds/corrections or attest merchant link | — | — | Shop | Shop | Review reconciliation |
| Create listing, branch, logo and staff invitation | — | — | — | Shop | — |
| Block calendar for maintenance | — | Shop | — | Shop | — |
| Submit shop | Verified account | Verified account | Verified account | Verified account | Verified account |
| Approve/reject shops | — | — | — | — | Yes |

## Integration contracts

- Booking availability is authoritative. Fleet's date search discards blocked units. Booking obtains eligibility, price and terms directly from Fleet when it allocates the calendar.
- Payments validates transaction identity, merchant context, reference, currency, amount and success before asking Booking to confirm. The result is durable and reconciliation retries downstream failures. Sandbox checkout uses ABA's Payment Link API. The existing Merchant Link path requires authorized manual attestation.
- Booking stores the state change and its outbox event in one transaction. Event types are `booking.confirmed` and `rental.returned`. The envelope includes `id`, `type`, `schema_version`, `timestamp`, `booking_id`, `tenant_id` and `request_id`. The worker looks up the verified mailbox with a private request. Optional Kafka cannot block booking.
- DataEF province, district and commune exports come from Cambodia's Ministry of Land Management, Urban Planning and Construction and are published by the Ministry of Economy and Finance's DataEF portal. The original Khmer and English names, zero-padded codes, hierarchy, publication source and import time are preserved. The local demo fixture is labeled in the data. DataEF is public data. No CamDX access is configured. [DataEF terms of use](https://data.mef.gov.kh/terms-of-use) · [Province dataset](https://data.mef.gov.kh/datasets/pd_66a8603700604c000123e144) · [District dataset](https://data.mef.gov.kh/datasets/pd_66a8603800604c000123e145) · [Commune dataset](https://data.mef.gov.kh/datasets/pd_66a8603900604c000123e146)
