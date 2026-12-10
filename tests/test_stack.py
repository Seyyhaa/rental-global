import hashlib
import os
import random
import secrets
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
import psycopg
import pytest
from PIL import Image

PORTS = {"identity": 8001, "fleet": 8002, "booking": 8003, "payments": 8004, "media": 8005}
INTERNAL = {"X-Internal-Key": os.getenv("INTERNAL_KEY", "synthetic-native-internal-66c2")}
PASSWORD = "MotoKh-demo-2026"


def call(service, path, method="GET", headers=None, **kwargs):
    base = os.getenv(f"{service.upper()}_TEST_URL", f"http://127.0.0.1:{PORTS[service]}")
    return httpx.request(method, base + "/v1/" + path, headers=headers, timeout=20, **kwargs)


def db(service):
    value = os.environ[f"{service.upper()}_DATABASE_URL"].replace("postgresql+psycopg:", "postgresql:")
    return psycopg.connect(value)


def expect(response, status):
    assert response.status_code == status, response.text
    return response.json()


def token(user):
    result = expect(call("identity", "login", "POST", json={"email": f"{user}@example.test", "password": PASSWORD}), 200)
    return {"Authorization": "Bearer " + result["token"]}


@pytest.fixture
def renter():
    return token("renter")


def dates():
    start = datetime.now(UTC).replace(second=0, microsecond=0) + timedelta(days=random.randint(35, 8000))
    return {"start": start.isoformat(), "end": (start + timedelta(days=1)).isoformat()}


def book(renter, span, method="cash", key=None):
    return call("booking", "bookings", "POST", {**renter, "Idempotency-Key": key or uuid4().hex},
                json={**span, "bike_id": "demo-scooter", "payment_method": method})


def png(noise=False):
    image = (Image.frombytes("RGB", (96, 96), random.Random(19).randbytes(96 * 96 * 3)) if noise
             else Image.new("RGB", (8, 8), "#298361"))
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def test_availability_concurrent_retry_cancel_and_half_open(renter):
    span = dates()
    keys = [uuid4().hex, uuid4().hex]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda key: book(renter, span, key=key), keys))
    assert sorted(result.status_code for result in results) == [201, 409], [result.text for result in results]
    index = next(i for i, result in enumerate(results) if result.status_code == 201)
    winner = results[index].json()["id"]
    assert expect(book(renter, span, key=keys[index]), 201)["id"] == winner
    adjacent = {"start": span["end"], "end": (datetime.fromisoformat(span["end"]) + timedelta(days=1)).isoformat()}
    adjacent_id = expect(book(renter, adjacent), 201)["id"]
    expect(call("booking", f"bookings/{winner}/cancel", "POST", renter), 200)
    replacement = expect(book(renter, span), 201)["id"]
    for id_ in (adjacent_id, replacement):
        expect(call("booking", f"bookings/{id_}/cancel", "POST", renter), 200)


def test_cash_returns_and_private_media_across_tenants(renter):
    owner, outsider, admin = token("owner"), token("other"), token("admin")
    result = expect(book(renter, dates()), 201)
    id_ = result["id"]
    stem = f"bookings/{id_}"
    for service, path in (("booking", stem), ("payments", stem), ("booking", f"{stem}/inspections")):
        expect(call(service, path, headers=outsider), 403)
    receipt = {"amount_minor": 400, "currency": "USD", "category": "rental", "receipt": f"CASH-{id_}"}
    expect(call("payments", f"{stem}/cash", "POST", outsider, json=receipt), 403)
    first = expect(call("payments", f"{stem}/cash", "POST", owner, json=receipt), 201)
    assert expect(call("payments", f"{stem}/cash", "POST", owner, json=receipt), 201)["id"] == first["id"]
    deposit = {"amount_minor": result["deposit_minor"], "currency": "USD", "category": "deposit", "receipt": f"HOLD-{id_}"}
    expect(call("payments", f"{stem}/cash", "POST", owner, json=deposit), 201)
    pickup = {"registration": result["snapshot"]["registration"], "fuel_percent": 80, "odometer_km": 4500,
              "accessories": "Helmet", "condition": "Synthetic evidence", "photos": []}
    for _ in range(2):
        expect(call("booking", f"{stem}/inspections/pickup", "POST", owner, json=pickup), 200)
    upload = f"shops/demo-shop/return/{id_}"
    headers = {**owner, "Content-Type": "image/png"}
    expect(call("media", upload, "POST", {**outsider, "Content-Type": "image/png"}, content=png()), 403)
    expect(call("media", upload, "POST", headers, content=b"invalid"), 422)
    expect(call("media", upload, "POST", headers, content=b"x" * (5 * 1024**2 + 1)), 413)
    uploaded = expect(call("media", upload, "POST", headers, content=png()), 201)
    file_path = f"files/{uploaded['id']}/signed"
    for actor in (outsider, renter):
        expect(call("media", file_path, headers=actor), 403)
    dropoff = {**pickup, "odometer_km": 4508, "photos": [uploaded["id"]]}
    expect(call("booking", f"{stem}/inspections/return", "POST", owner, json=dropoff), 200)
    assert expect(call("booking", stem, headers=renter), 200)["status"] == "returned"
    status = expect(call("payments", stem, headers=renter), 200)
    assert status["rental_due_minor"] == result["rental_minor"] - 400
    assert status["deposit_held_minor"] == result["deposit_minor"]
    damage = {"amount_minor": 250, "currency": "USD", "category": "damage",
              "receipt": f"DAMAGE-{id_}", "note": "Synthetic scratch assessment"}
    expect(call("payments", f"{stem}/damage-assessments", "POST", outsider, json=damage), 403)
    assessed = expect(call("payments", f"{stem}/damage-assessments", "POST", owner, json=damage), 201)
    assert expect(call("payments", f"{stem}/damage-assessments", "POST", owner, json=damage), 201)["id"] == assessed["id"]
    status = expect(call("payments", stem, headers=renter), 200)
    assert status["damage_due_minor"] == 250 and status["damage_collected_minor"] == 0
    parsed = urlsplit(expect(call("media", file_path, headers=renter), 200)["url"])
    image = call("media", parsed.path.removeprefix("/api/media/") + "?" + parsed.query)
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"
    expect(call("media", file_path, headers=outsider), 403)
    expect(call("booking", f"{stem}/receipt", headers=renter), 200)
    expect(call("booking", f"{stem}/receipt", headers=outsider), 403)
    expect(call("booking", f"{stem}/inspections/return/acknowledgment", "PUT", renter,
                json={"value": "disputed"}), 200)
    assert any(d["booking_id"] == id_ for d in expect(call("booking", "admin/disputes", headers=admin), 200))
    expect(call("booking", f"admin/disputes/{id_}/return", "PUT", admin,
                json={"note": "Synthetic dispute reviewed."}), 200)


def test_maintenance_blocks_listing_filter_and_booking(renter):
    span = dates()
    owner = token("owner")
    route = "shops/demo-shop/bikes/demo-scooter/maintenance"
    item = expect(call("fleet", route, "POST", owner, json={
        **span, "reason": "Synthetic scheduled service", "key": uuid4().hex,
    }), 201)
    expect(book(renter, span), 409)
    listings = expect(call("fleet", "listings", params={"destination": "Phnom Penh", **span}), 200)
    assert all(row["id"] != "demo-scooter" for row in listings)
    expect(call("fleet", f"{route}/{item['id']}", "DELETE", owner), 200)
    id_ = expect(book(renter, span), 201)["id"]
    expect(call("booking", f"bookings/{id_}/cancel", "POST", renter), 200)


def test_verification_expiry_and_internal_route_isolation(renter):
    address = f"verify-{uuid4().hex}@example.test"
    expect(call("identity", "register", "POST", json={"email": address, "password": PASSWORD}), 202)
    expired, one_use = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with db("identity") as connection:
        for value, offset in ((expired, timedelta(seconds=-10)), (one_use, timedelta(minutes=5))):
            connection.execute("""
                INSERT INTO tokens(digest,user_id,kind,target,expires_at)
                SELECT %s,id,'verify',email,%s FROM users WHERE email=%s
            """, (hashlib.sha256(value.encode()).hexdigest(), datetime.now(UTC) + offset, address))
    expect(call("identity", "verify", "POST", json={"token": expired}), 400)
    expect(call("identity", "verify", "POST", json={"token": one_use}), 200)
    expect(call("identity", "verify", "POST", json={"token": one_use}), 400)
    expect(call("identity", "internal/users/renter/email", headers=renter), 403)
    expect(call("booking", "internal/bookings/private", headers=renter), 403)


def test_linked_payment_matches_and_is_idempotent(renter):
    reservation = expect(book(renter, dates(), method="khqr"), 201)
    stem = f"bookings/{reservation['id']}"
    reference = expect(call("payments", f"{stem}/checkout", "POST", renter), 201)["reference"]

    def prepare(overrides):
        return expect(call("payments", f"internal/fixture/{reference}", "PUT", INTERNAL, json=overrides), 200)["tran_id"]

    def verify(transaction):
        return call("payments", "callback", "POST", json={"merchant_ref_no": reference, "tran_id": transaction})

    for overrides in ({"amount_minor": reservation["rental_minor"] + 1}, {"currency": "KHR"}):
        assert expect(verify(prepare(overrides)), 200)["state"] == "pending_verification"
    assert expect(call("booking", stem, headers=renter), 200)["status"] == "pending"
    transaction = prepare({})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(verify, (transaction, transaction)))
    for result in results:
        assert expect(result, 200)["state"] == "confirmed"
    paid = expect(call("payments", stem, headers=renter), 200)
    assert len(paid["receipts"]) == 1 and paid["rental_due_minor"] == 0
    with db("booking") as connection:
        assert connection.execute("""
            SELECT count(*) FROM outbox WHERE type='booking.confirmed' AND payload->>'booking_id'=%s
        """, (reservation["id"],)).fetchone()[0] == 1


def test_expired_hold_releases_calendar_and_late_success_reconciles(renter):
    span = dates()
    reservation = expect(book(renter, span, method="khqr"), 201)
    id_ = reservation["id"]
    reference = expect(call("payments", f"bookings/{id_}/checkout", "POST", renter), 201)["reference"]
    with db("booking") as connection:
        connection.execute("UPDATE reservations SET expires_at=now()-interval '1 second' WHERE id=%s", (id_,))
    replacement = expect(book(renter, span), 201)["id"]
    transaction = expect(call("payments", f"internal/fixture/{reference}", "PUT", INTERNAL, json={}), 200)
    result = expect(call("payments", "callback", "POST", json={
        "merchant_ref_no": reference, "tran_id": transaction["tran_id"],
    }), 200)
    assert result["state"] == "reconciliation"
    assert expect(call("booking", f"bookings/{id_}", headers=renter), 200)["status"] == "expired"
    expect(call("booking", f"bookings/{replacement}/cancel", "POST", renter), 200)


def test_manual_merchant_link_requires_staff_attestation(renter):
    owner, other = token("owner"), token("other")
    link = "https://dpayment-euat.payway.com.kh/motokh-local-fixture"
    expect(call("payments", "shops/demo-shop/merchant-link", "PUT", owner, json={"url": link}), 200)
    item = expect(book(renter, dates(), method="merchant_link"), 201)
    stem = f"bookings/{item['id']}"
    attempt = expect(call("payments", f"{stem}/checkout", "POST", renter), 201)
    assert attempt["state"] == "manual" and attempt["checkout_url"] == link
    assert expect(call("booking", stem, headers=renter), 200)["status"] == "pending"
    receipt = {"amount_minor": item["rental_minor"], "currency": "USD", "category": "rental",
               "receipt": f"BANK-{uuid4().hex}", "note": "Synthetic merchant receipt verified by staff"}
    expect(call("payments", f"{stem}/manual", "POST", other, json=receipt), 403)
    expect(call("payments", f"{stem}/manual", "POST", owner, json={**receipt, "currency": "KHR"}), 409)
    assert expect(call("payments", f"{stem}/manual", "POST", owner, json=receipt), 200)["state"] == "confirmed"
    with db("payments") as connection:
        saved = connection.execute("""
            SELECT note FROM payment_audit WHERE reference=%s AND operation='payment.manually_reconciled'
        """, (attempt["reference"],)).fetchone()
        assert saved == (receipt["note"],)
    expect(call("booking", f"{stem}/cancel", "POST", renter), 200)


def test_concurrent_storage_quota_and_public_listing_reads():
    owner, admin = token("owner"), token("admin")
    tenant = expect(call("identity", "shops", "POST", owner, json={"name": f"Fixture {uuid4().hex[:8]}"}), 201)["id"]
    expect(call("identity", f"admin/shops/{tenant}", "PUT", admin, json={"status": "approved"}), 200)
    root = f"shops/{tenant}"
    branch = expect(call("fleet", f"{root}/branches", "POST", owner, json={
        "name": "Quota branch", "address": "Demo address", "place_code": "12",
    }), 201)["id"]
    content = {
        "name": "Quota test unit", "registration": "QUOTA", "kind": "scooter", "daily_minor": 500,
        "deposit_minor": 0, "currency": "USD", "terms": "Demo terms", "published": False, "branch_id": branch,
    }
    bike = expect(call("fleet", f"{root}/bikes", "POST", owner, json=content), 201)["id"]
    path = f"{root}/listing/{bike}"
    raw = png(noise=True)
    headers = {**owner, "Content-Type": "image/png"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: call("media", path, "POST", headers, content=raw), range(2)))
    assert sorted(result.status_code for result in results) == [201, 409], [response.text for response in results]
    image = next(response.json()["id"] for response in results if response.status_code == 201)
    file_path = f"files/{image}/signed"
    expect(call("media", file_path), 401)
    expect(call("fleet", f"{root}/bikes/{bike}", "PUT", owner, json={**content, "published": True, "images": [image]}), 200)
    expect(call("media", file_path), 200)
    expect(call("fleet", f"{root}/bikes/{bike}", "PUT", owner, json={**content, "images": [image]}), 200)
