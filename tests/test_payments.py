import pytest

from app.services.settlement import net_balances


@pytest.fixture()
def trip(client, make_user):
    """Anubha paid Rs 100 dinner, split equally with Rahul and Simran.

    Shares are 3334 / 3333 / 3333 paise, so Rahul and Simran each owe Anubha 3333.
    """
    anubha, anubha_id = make_user("Anubha", "a@test.com")
    rahul, rahul_id = make_user("Rahul", "r@test.com")
    simran, simran_id = make_user("Simran", "s@test.com")
    outsider, _ = make_user("Outsider", "o@test.com")
    group_id = client.post("/groups", json={"name": "Trip"}, headers=anubha).json()["id"]
    for email in ("r@test.com", "s@test.com"):
        client.post(f"/groups/{group_id}/members", json={"email": email}, headers=anubha)
    client.post(
        f"/groups/{group_id}/expenses",
        json={"description": "Dinner", "amount_paise": 10000, "split_type": "equal"},
        headers=anubha,
    )
    return {
        "group": group_id, "anubha": anubha, "rahul": rahul, "simran": simran,
        "outsider": outsider, "anubha_id": anubha_id, "rahul_id": rahul_id,
        "simran_id": simran_id,
    }


def balances(client, trip):
    rows = client.get(f"/groups/{trip['group']}/balances", headers=trip["anubha"]).json()
    return {row["user_id"]: row["balance_paise"] for row in rows}


def pay(client, trip, payer, to_user_id, amount):
    return client.post(
        f"/groups/{trip['group']}/payments",
        json={"to_user_id": to_user_id, "amount_paise": amount},
        headers=trip[payer],
    )


def test_net_balances_include_payments():
    result = net_balances(
        paid={1: 10000}, owed={1: 3334, 2: 3333, 3: 3333}, member_ids=[1, 2, 3],
        payments_made={2: 3333}, payments_received={1: 3333},
    )
    assert result == {1: 3333, 2: 0, 3: -3333}
    assert sum(result.values()) == 0


def test_payment_reduces_what_is_owed(client, trip):
    response = pay(client, trip, "rahul", trip["anubha_id"], 3333)

    assert response.status_code == 201
    after = balances(client, trip)
    assert after[trip["rahul_id"]] == 0
    assert after[trip["anubha_id"]] == 3333
    assert after[trip["simran_id"]] == -3333
    assert sum(after.values()) == 0


def test_paying_every_suggested_settlement_clears_the_group(client, trip):
    plan = client.get(f"/groups/{trip['group']}/settle", headers=trip["anubha"]).json()
    names = {trip["rahul_id"]: "rahul", trip["simran_id"]: "simran"}

    for step in plan:
        payer = names[step["from_user_id"]]
        assert pay(client, trip, payer, step["to_user_id"], step["amount_paise"]).status_code == 201

    assert all(value == 0 for value in balances(client, trip).values())
    assert client.get(f"/groups/{trip['group']}/settle", headers=trip["anubha"]).json() == []


def test_cannot_pay_more_than_you_owe(client, trip):
    assert pay(client, trip, "rahul", trip["anubha_id"], 3334).status_code == 400


def test_someone_who_is_owed_money_cannot_pay(client, trip):
    assert pay(client, trip, "anubha", trip["rahul_id"], 100).status_code == 400


def test_cannot_pay_a_member_who_is_not_owed(client, trip):
    # Rahul owes money, but Simran is also a debtor, so she is not owed anything
    assert pay(client, trip, "rahul", trip["simran_id"], 100).status_code == 400


def test_cannot_pay_yourself_or_a_non_member(client, trip):
    assert pay(client, trip, "rahul", trip["rahul_id"], 100).status_code == 400
    assert pay(client, trip, "rahul", 9999, 100).status_code == 400


def test_non_members_cannot_record_or_list_payments(client, trip):
    assert pay(client, trip, "outsider", trip["anubha_id"], 100).status_code == 403
    response = client.get(f"/groups/{trip['group']}/payments", headers=trip["outsider"])
    assert response.status_code == 403


def test_undoing_a_payment_restores_the_debt(client, trip):
    payment_id = pay(client, trip, "rahul", trip["anubha_id"], 3333).json()["id"]
    path = f"/groups/{trip['group']}/payments/{payment_id}"

    assert client.delete(path, headers=trip["simran"]).status_code == 403  # not payer or creator
    assert client.delete(path, headers=trip["rahul"]).status_code == 204

    assert balances(client, trip)[trip["rahul_id"]] == -3333
    assert client.get(f"/groups/{trip['group']}/payments", headers=trip["anubha"]).json() == []
