import pytest
from pydantic import ValidationError

from app.config import Settings


def setup_group(client, make_user):
    owner, owner_id = make_user("Anubha", "a@test.com")
    rahul, rahul_id = make_user("Rahul", "r@test.com")
    simran, simran_id = make_user("Simran", "s@test.com")
    group_id = client.post("/groups", json={"name": "Trip"}, headers=owner).json()["id"]
    for email in ("r@test.com", "s@test.com"):
        client.post(f"/groups/{group_id}/members", json={"email": email}, headers=owner)
    return group_id, (owner, owner_id), (rahul, rahul_id), (simran, simran_id)


def add_dinner(client, group_id, headers, amount=9000):
    response = client.post(
        f"/groups/{group_id}/expenses",
        json={"description": "Dinner", "amount_paise": amount, "split_type": "equal"},
        headers=headers,
    )
    return response.json()["id"]


def test_payer_can_edit_and_balances_follow(client, make_user):
    group_id, (owner, _), (rahul, _), _ = setup_group(client, make_user)
    expense_id = add_dinner(client, group_id, rahul)  # Rahul pays, so Rahul is the payer

    response = client.put(
        f"/groups/{group_id}/expenses/{expense_id}",
        json={"description": "Dinner + drinks", "amount_paise": 12000, "split_type": "equal"},
        headers=rahul,
    )
    assert response.status_code == 200
    body = response.json()
    assert body["amount_paise"] == 12000
    assert sum(s["share_paise"] for s in body["splits"]) == 12000
    assert len(body["splits"]) == 3  # old splits were replaced, not added to

    balances = client.get(f"/groups/{group_id}/balances", headers=owner).json()
    assert sum(b["balance_paise"] for b in balances) == 0


def test_other_member_cannot_edit_or_delete(client, make_user):
    group_id, _, (rahul, _), (simran, _) = setup_group(client, make_user)
    expense_id = add_dinner(client, group_id, rahul)  # Simran is neither payer nor creator

    edit = client.put(
        f"/groups/{group_id}/expenses/{expense_id}",
        json={"description": "x", "amount_paise": 100, "split_type": "equal"},
        headers=simran,
    )
    delete = client.delete(f"/groups/{group_id}/expenses/{expense_id}", headers=simran)
    assert edit.status_code == 403
    assert delete.status_code == 403


def test_group_creator_can_delete_and_balances_return_to_zero(client, make_user):
    group_id, (owner, _), (rahul, _), _ = setup_group(client, make_user)
    expense_id = add_dinner(client, group_id, rahul)

    assert client.delete(f"/groups/{group_id}/expenses/{expense_id}", headers=owner).status_code == 204

    balances = client.get(f"/groups/{group_id}/balances", headers=owner).json()
    assert all(b["balance_paise"] == 0 for b in balances)
    assert client.get(f"/groups/{group_id}/expenses", headers=owner).json() == []


def test_expense_from_another_group_is_404(client, make_user):
    group_id, (owner, _), _, _ = setup_group(client, make_user)
    other_group = client.post("/groups", json={"name": "Other"}, headers=owner).json()["id"]
    expense_id = add_dinner(client, group_id, owner)

    response = client.delete(f"/groups/{other_group}/expenses/{expense_id}", headers=owner)
    assert response.status_code == 404


def test_production_refuses_the_default_secret_key():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production")
    # a private key is accepted
    assert Settings(_env_file=None, environment="production", secret_key="x" * 40)
