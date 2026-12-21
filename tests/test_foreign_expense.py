from decimal import Decimal

import pytest

from app.routers import expenses as expenses_router
from app.services.currency import RateServiceUnavailable, UnsupportedCurrency


@pytest.fixture()
def group(client, make_user):
    owner, owner_id = make_user("Anubha", "a@test.com")
    _, rahul_id = make_user("Rahul", "r@test.com")
    group_id = client.post("/groups", json={"name": "Trip"}, headers=owner).json()["id"]
    client.post(f"/groups/{group_id}/members", json={"email": "r@test.com"}, headers=owner)
    return {"id": group_id, "owner": owner, "owner_id": owner_id, "rahul_id": rahul_id}


def fake_conversion(monkeypatch, rate="83.5"):
    """USD -> INR at a fixed rate, without calling the real API."""

    def fake(amount, base, quote="INR"):
        rate_value = Decimal(rate)
        return rate_value, int((amount * rate_value * 100).to_integral_value())

    monkeypatch.setattr(expenses_router, "convert_to_paise", fake)


def post_expense(client, group, body):
    return client.post(f"/groups/{group['id']}/expenses", json=body, headers=group["owner"])


def test_foreign_expense_is_converted_and_remembered(client, group, monkeypatch):
    fake_conversion(monkeypatch)

    response = post_expense(client, group, {
        "description": "Museum tickets", "currency": "usd", "amount": "10.00",
        "split_type": "equal"})

    assert response.status_code == 201
    body = response.json()
    assert body["amount_paise"] == 83500          # Rs 835.00
    assert body["currency"] == "USD"
    assert body["original_amount_minor"] == 1000  # 10.00 USD = 1000 cents
    assert Decimal(body["exchange_rate"]) == Decimal("83.5")
    assert sum(s["share_paise"] for s in body["splits"]) == 83500


def test_balances_use_the_converted_amount(client, group, monkeypatch):
    fake_conversion(monkeypatch)
    post_expense(client, group, {
        "description": "Museum", "currency": "USD", "amount": "10.00", "split_type": "equal"})

    balances = client.get(f"/groups/{group['id']}/balances", headers=group["owner"]).json()
    by_user = {b["user_id"]: b["balance_paise"] for b in balances}
    assert by_user[group["owner_id"]] == 41750    # paid 83500, own share 41750
    assert by_user[group["rahul_id"]] == -41750
    assert sum(by_user.values()) == 0


def test_inr_expense_stores_no_conversion_details(client, group):
    response = post_expense(client, group, {
        "description": "Dinner", "amount_paise": 9000, "split_type": "equal"})

    body = response.json()
    assert body["currency"] == "INR"
    assert body["original_amount_minor"] is None
    assert body["exchange_rate"] is None


def test_exact_split_is_rejected_for_foreign_currency(client, group, monkeypatch):
    fake_conversion(monkeypatch)
    response = post_expense(client, group, {
        "description": "Museum", "currency": "USD", "amount": "10.00",
        "split_type": "exact",
        "splits": [{"user_id": group["owner_id"], "amount_paise": 500}]})
    assert response.status_code == 400


@pytest.mark.parametrize("body", [
    {"description": "x", "split_type": "equal", "currency": "USD"},                       # no amount
    {"description": "x", "split_type": "equal", "currency": "USD", "amount_paise": 500},  # wrong field
    {"description": "x", "split_type": "equal", "amount": "5.00"},                        # INR + amount
    {"description": "x", "split_type": "equal"},                                          # INR, nothing
])
def test_amount_fields_must_match_the_currency(client, group, body):
    assert post_expense(client, group, body).status_code == 422


def test_unknown_currency_gives_400(client, group, monkeypatch):
    def fake(amount, base, quote="INR"):
        raise UnsupportedCurrency("Unsupported currency: ZZZ")

    monkeypatch.setattr(expenses_router, "convert_to_paise", fake)
    response = post_expense(client, group, {
        "description": "x", "currency": "ZZZ", "amount": "5.00", "split_type": "equal"})
    assert response.status_code == 400


def test_exchange_service_down_gives_502(client, group, monkeypatch):
    def fake(amount, base, quote="INR"):
        raise RateServiceUnavailable("not reachable")

    monkeypatch.setattr(expenses_router, "convert_to_paise", fake)
    response = post_expense(client, group, {
        "description": "x", "currency": "USD", "amount": "5.00", "split_type": "equal"})
    assert response.status_code == 502


def test_editing_an_expense_can_switch_it_to_a_foreign_currency(client, group, monkeypatch):
    fake_conversion(monkeypatch)
    created = post_expense(client, group, {
        "description": "Dinner", "amount_paise": 9000, "split_type": "equal"}).json()

    response = client.put(
        f"/groups/{group['id']}/expenses/{created['id']}",
        json={"description": "Dinner", "currency": "USD", "amount": "10.00",
              "split_type": "equal"},
        headers=group["owner"])

    assert response.status_code == 200
    assert response.json()["amount_paise"] == 83500
    assert response.json()["currency"] == "USD"
