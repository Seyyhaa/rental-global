import hashlib
import secrets
from uuid import uuid4

from psycopg.types.json import Jsonb

from test_stack import PASSWORD, book, call, dates, db, expect, token


def test_finance_invitation_and_scoped_access():
    email = f"finance-{uuid4().hex}@example.test"
    expect(call("identity", "register", "POST", json={"email": email, "password": PASSWORD}), 202)
    verification, invite = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    def digest(value):
        return hashlib.sha256(value.encode()).hexdigest()
    with db("identity") as connection:
        connection.execute("""
            INSERT INTO tokens(digest,user_id,kind,target,expires_at)
            SELECT %s,id,'verify',email,now()+interval '5 minutes' FROM users WHERE email=%s
        """, (digest(verification), email))
    expect(call("identity", "verify", "POST", json={"token": verification}), 200)
    owner = token("owner")
    expect(call("identity", "shops/demo-shop/invite", "POST", owner, json={"email": email, "role": "finance"}), 202)
    with db("identity") as connection:
        connection.execute("""
            INSERT INTO tokens(digest,kind,target,data,expires_at)
            VALUES (%s,'invite',%s,%s,now()+interval '5 minutes')
        """, (digest(invite), f"demo-shop:{email}", Jsonb({"tenant": "demo-shop", "email": email, "role": "finance"})))
    result = expect(call("identity", "login", "POST", json={"email": email, "password": PASSWORD}), 200)
    finance = {"Authorization": "Bearer " + result["token"]}
    expect(call("identity", "invite", "POST", finance, json={"token": invite}), 200)
    expect(call("identity", "invite", "POST", finance, json={"token": invite}), 400)
    membership = expect(call("identity", "me", headers=finance), 200)["memberships"]
    assert membership[0]["tenant_id"] == "demo-shop" and membership[0]["role"] == "finance"
    assert expect(call("booking", "bookings", headers=finance, params={"tenant": "demo-shop"}), 200) is not None
    expect(call("booking", "bookings", headers=finance, params={"tenant": "other-shop"}), 403)
    renter = token("renter")
    booking = expect(book(renter, dates()), 201)
    path = f"bookings/{booking['id']}"
    expect(call("booking", path, headers=finance), 200)
    expect(call("booking", path + "/inspections", headers=finance), 403)
    expect(call("payments", path, headers=finance), 200)
    receipt = expect(call("payments", path + "/cash", "POST", finance, json={
        "amount_minor": 300, "currency": "USD", "receipt": f"MATRIX-{booking['id']}", "category": "rental",
    }), 201)
    expect(call("payments", path + "/adjustments", "POST", finance, json={
        "amount_minor": 300, "currency": "USD", "receipt": f"REVERSE-{booking['id']}", "category": "rental",
        "original_id": receipt["id"], "kind": "correction", "note": "Synthetic correction",
    }), 201)
    assert expect(call("payments", path, headers=finance), 200)["rental_paid_minor"] == 0
    expect(call("booking", path + "/cancel", "POST", renter), 200)
