import pytest


@pytest.fixture()
def trip(client, make_user):
    """A group holding an expense (with its splits) and a payment, so a delete has real work to do."""
    anubha, anubha_id = make_user("Anubha", "a@test.com")
    rahul, rahul_id = make_user("Rahul", "r@test.com")
    outsider, _ = make_user("Outsider", "o@test.com")
    group_id = client.post("/groups", json={"name": "Goa Trip"}, headers=anubha).json()["id"]
    client.post(f"/groups/{group_id}/members", json={"email": "r@test.com"}, headers=anubha)
    client.post(
        f"/groups/{group_id}/expenses",
        json={"description": "Dinner", "amount_paise": 9000, "split_type": "equal"},
        headers=anubha,
    )
    # Rahul owes Rs 45, and pays it back
    paid = client.post(
        f"/groups/{group_id}/payments",
        json={"to_user_id": anubha_id, "amount_paise": 4500},
        headers=rahul,
    )
    assert paid.status_code == 201
    return {"group": group_id, "anubha": anubha, "rahul": rahul, "outsider": outsider}


def test_creator_deletes_the_group_with_its_expenses_and_payments(client, trip):
    group = trip["group"]

    response = client.delete(f"/groups/{group}", headers=trip["anubha"])

    assert response.status_code == 204
    assert client.get(f"/groups/{group}", headers=trip["anubha"]).status_code == 404
    assert client.get(f"/groups/{group}/expenses", headers=trip["anubha"]).status_code == 404
    assert client.get("/groups", headers=trip["anubha"]).json() == []
    assert client.get("/groups", headers=trip["rahul"]).json() == []  # gone for everyone


def test_a_member_who_did_not_create_the_group_cannot_delete_it(client, trip):
    group = trip["group"]

    assert client.delete(f"/groups/{group}", headers=trip["rahul"]).status_code == 403

    assert client.get(f"/groups/{group}", headers=trip["rahul"]).status_code == 200  # still there


def test_outsiders_and_visitors_cannot_delete(client, trip):
    group = trip["group"]
    assert client.delete(f"/groups/{group}", headers=trip["outsider"]).status_code == 403
    assert client.delete(f"/groups/{group}").status_code == 401
    assert client.get(f"/groups/{group}", headers=trip["anubha"]).status_code == 200


def test_deleting_a_group_that_does_not_exist_is_a_404(client, trip):
    assert client.delete("/groups/9999", headers=trip["anubha"]).status_code == 404


def test_deleting_one_group_leaves_the_others_alone(client, trip):
    twin = client.post("/groups", json={"name": "Goa Trip"}, headers=trip["anubha"]).json()["id"]

    assert client.delete(f"/groups/{trip['group']}", headers=trip["anubha"]).status_code == 204

    remaining = client.get("/groups", headers=trip["anubha"]).json()
    assert [group["id"] for group in remaining] == [twin]
