def create_group_with_members(client, owner_headers, member_emails):
    group_id = client.post(
        "/groups", json={"name": "Goa Trip"}, headers=owner_headers
    ).json()["id"]
    for email in member_emails:
        client.post(
            f"/groups/{group_id}/members", json={"email": email}, headers=owner_headers
        )
    return group_id


# ---------- auth ----------
def test_register_and_duplicate_email(client):
    body = {"name": "Anubha", "email": "a@test.com", "password": "password123"}
    first = client.post("/auth/register", json=body)
    assert first.status_code == 201
    assert "password" not in first.json()  # never leak the password

    second = client.post("/auth/register", json=body)
    assert second.status_code == 400


def test_login_with_wrong_password_fails(client, make_user):
    make_user("Anubha", "a@test.com")
    response = client.post(
        "/auth/login", data={"username": "a@test.com", "password": "wrong-password"}
    )
    assert response.status_code == 401


def test_protected_route_needs_a_token(client):
    assert client.get("/auth/me").status_code == 401


# ---------- groups ----------
def test_only_members_can_see_a_group(client, make_user):
    owner, _ = make_user("Anubha", "a@test.com")
    outsider, _ = make_user("Outsider", "o@test.com")
    group_id = create_group_with_members(client, owner, [])

    assert client.get(f"/groups/{group_id}", headers=owner).status_code == 200
    assert client.get(f"/groups/{group_id}", headers=outsider).status_code == 403


# ---------- expenses ----------
def test_equal_expense_saves_shares_that_add_up(client, make_user):
    owner, _ = make_user("Anubha", "a@test.com")
    make_user("Rahul", "r@test.com")
    make_user("Simran", "s@test.com")
    group_id = create_group_with_members(client, owner, ["r@test.com", "s@test.com"])

    response = client.post(
        f"/groups/{group_id}/expenses",
        json={"description": "Dinner", "amount_paise": 10000, "split_type": "equal"},
        headers=owner,
    )
    assert response.status_code == 201
    shares = [s["share_paise"] for s in response.json()["splits"]]
    assert sum(shares) == 10000


def test_exact_expense_with_wrong_total_is_rejected(client, make_user):
    owner, owner_id = make_user("Anubha", "a@test.com")
    group_id = create_group_with_members(client, owner, [])

    response = client.post(
        f"/groups/{group_id}/expenses",
        json={
            "description": "Cab",
            "amount_paise": 9000,
            "split_type": "exact",
            "splits": [{"user_id": owner_id, "amount_paise": 5000}],
        },
        headers=owner,
    )
    assert response.status_code == 400


# ---------- balances and settlement ----------
def test_balances_sum_to_zero_and_settlement_is_correct(client, make_user):
    anubha, anubha_id = make_user("Anubha", "a@test.com")
    rahul, rahul_id = make_user("Rahul", "r@test.com")
    _, simran_id = make_user("Simran", "s@test.com")
    group_id = create_group_with_members(client, anubha, ["r@test.com", "s@test.com"])

    # Anubha pays Rs 100 dinner, split equally among the three
    client.post(
        f"/groups/{group_id}/expenses",
        json={"description": "Dinner", "amount_paise": 10000, "split_type": "equal"},
        headers=anubha,
    )
    # Rahul pays Rs 90 cab; Anubha's share Rs 50, Rahul's share Rs 40
    client.post(
        f"/groups/{group_id}/expenses",
        json={
            "description": "Cab",
            "amount_paise": 9000,
            "split_type": "exact",
            "splits": [
                {"user_id": anubha_id, "amount_paise": 5000},
                {"user_id": rahul_id, "amount_paise": 4000},
            ],
        },
        headers=rahul,
    )

    balances = client.get(f"/groups/{group_id}/balances", headers=anubha).json()
    by_user = {b["user_id"]: b["balance_paise"] for b in balances}
    assert sum(by_user.values()) == 0
    assert by_user[simran_id] == -3333  # Simran only owes, never paid

    payments = client.get(f"/groups/{group_id}/settle", headers=anubha).json()
    assert len(payments) == 2
    assert all(p["from_user_id"] == simran_id for p in payments)
    assert sum(p["amount_paise"] for p in payments) == 3333
