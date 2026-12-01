"""Every SpeakBill module is inside a plan. Barkat extras are included too."""
from __future__ import annotations

from app import accounts, plans
from app.plans import PlanError
from conftest import make_client


def test_higher_plan_contains_the_one_below():
    shop = plans.features_of("shop")
    starter = plans.features_of("starter")
    business = plans.features_of("business")
    enterprise = plans.features_of("enterprise")
    assert shop < starter < business < enterprise
    for extra in ("khata", "offline", "quotations", "einvoice", "eway", "expense", "ocr", "voice"):
        assert extra in shop
    assert "recurring" in business
    assert "recurring" not in starter
    assert "loyalty" in enterprise
    assert "loyalty" not in business
    assert "communication" in enterprise


def test_yearly_is_twenty_percent_off_and_old_names_still_resolve():
    catalog = {row["id"]: row for row in plans.catalog()}
    assert catalog["shop"]["monthly_rupees"] == 0
    assert catalog["starter"]["monthly_rupees"] == 749
    assert catalog["starter"]["yearly_rupees"] == 599
    assert catalog["business"]["monthly_rupees"] == 1699
    assert catalog["business"]["yearly_rupees"] == 1359
    assert catalog["enterprise"]["monthly_rupees"] == 4999
    assert catalog["enterprise"]["yearly_rupees"] == 3999
    assert plans.resolve("gst_pro") == "business"
    assert plans.resolve("free") == "shop"
    assert "einvoice" in plans.features_of("gst_pro")
    enterprise_ids = {m["id"] for m in catalog["enterprise"]["modules"]}
    shop_ids = {m["id"] for m in catalog["shop"]["modules"]}
    assert shop_ids < enterprise_ids
    assert any(m["extra"] and m["id"] == "khata" for m in catalog["shop"]["modules"])


def test_expense_is_included_on_the_free_plan():
    owner = accounts.signup(
        "9755511001", "2468", "Inclusive Kharcha",
        profile={"upi_id": "kharcha@upi"},
    )
    c = make_client(owner["token"])
    made = c.post("/api/expenses", json={
        "category": "Bijli", "amount": "1250.50", "pay_mode": "cash",
    })
    assert made.status_code == 200
    assert made.json()["amount_paise"] == 125050
    listed = c.get("/api/modules").json()
    assert listed["expense"] is True
    assert listed["expenses"][0]["category"] == "Bijli"
    assert c.post("/api/recurring", json={"spoken": "Ramesh ko 1 bag 100 cash"}).status_code == 403


def test_repeat_bill_opens_a_draft_and_does_not_stamp():
    owner = accounts.signup(
        "9755511002", "2468", "Inclusive Repeat",
        profile={"upi_id": "repeat@upi"},
    )
    accounts.set_plan(owner["shop"]["slug"], "business")
    c = make_client(owner["token"])
    c.post("/api/skus", json={"name": "Bag", "aliases": ["bag"], "last_rate": 100})
    added = c.post("/api/recurring", json={
        "spoken": "walkin ko 1 bag 100 cash", "every_days": 30,
    })
    assert added.status_code == 200
    spawned = c.post("/api/recurring/spawn")
    assert spawned.status_code == 200
    assert spawned.json()["drafts"][0]["draft_id"] > 0
    assert c.get("/api/bills").json()["count"] == 0
    me = c.get("/api/me").json()
    assert "recurring" in me["plan"]["features"]
    assert me["plan"]["plan"] == "business"


def test_loyalty_points_come_from_a_stamped_bill_and_do_not_rewrite_it():
    owner = accounts.signup(
        "9755511003", "2468", "Inclusive Points",
        profile={"upi_id": "points@upi"},
    )
    accounts.set_plan(owner["shop"]["slug"], "enterprise")
    c = make_client(owner["token"])
    c.post("/api/parties", json={"name": "Ramesh", "phone": "9876501234"})
    c.post("/api/skus", json={"name": "Bag", "aliases": ["bag"], "last_rate": 380})
    heard = c.post("/api/hear", json={"text": "Ramesh ko 40 bag 380 pe udhaar"}).json()
    stamped = c.post(f"/api/drafts/{heard['draft_id']}/stamp")
    assert stamped.status_code == 200
    total = stamped.json()["grand_total_paise"]
    points = c.get("/api/modules").json()["points"]
    assert points[0]["name"] == "Ramesh"
    assert points[0]["points"] == total // 10000
    again = c.get("/api/modules").json()["points"][0]["points"]
    assert again == points[0]["points"]
    redeemed = c.post("/api/loyalty/redeem", json={
        "party_id": points[0]["party_id"], "points": 1,
    })
    assert redeemed.status_code == 200
    assert redeemed.json()["points"] == again - 1
    # The bill total is untouched.
    bill = c.get(f"/api/bills/{stamped.json()['instrument_id']}").json()
    assert bill["grand_total_paise"] == total


def test_user_cap_and_branch_cap_are_the_included_limits(monkeypatch):
    owner = accounts.signup(
        "9755511004", "2468", "Inclusive Cap",
        profile={"upi_id": "cap@upi"},
    )
    slug = owner["shop"]["slug"]

    def tight(_slug: str) -> dict:
        return {"plan": "shop", "status": "active", "features": plans.features_of("shop"),
                "limits": {"branches": 1, "users": 1, "invoices": None},
                "monthly_rupees": 0, "yearly_rupees": 0}

    monkeypatch.setattr(plans, "of_slug", tight)
    try:
        accounts.invite(owner["phone"], slug, "9755511005", "1357", "VIEWER")
        raised = False
    except accounts.AuthError:
        raised = True
    assert raised
    try:
        plans.assert_under(slug, "branches", 1)
        blocked = False
    except PlanError:
        blocked = True
    assert blocked
