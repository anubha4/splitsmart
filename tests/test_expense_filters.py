from datetime import datetime, timedelta, timezone

import pytest


@pytest.fixture()
def trip(client, make_user):
    anubha, anubha_id = make_user("Anubha", "a@test.com")
    rahul, rahul_id = make_user("Rahul", "r@test.com")
    outsider, _ = make_user("Outsider", "o@test.com")
    group_id = client.post("/groups", json={"name": "Trip"}, headers=anubha).json()["id"]
    client.post(f"/groups/{group_id}/members", json={"email": "r@test.com"}, headers=anubha)

    def add(description, amount, paid_by, headers=anubha):
        body = {"description": description, "amount_paise": amount, "split_type": "equal"}
        body["paid_by"] = paid_by
        response = client.post(f"/groups/{group_id}/expenses", json=body, headers=headers)
        assert response.status_code == 201
        return response.json()["id"]

    add("Dinner at Taj", 9000, anubha_id)
    add("Cab to airport", 3000, rahul_id)
    add("Movie tickets", 6000, anubha_id)
    add("100% fun park", 1500, rahul_id)
    return {"group": group_id, "anubha": anubha, "rahul": rahul, "outsider": outsider,
            "anubha_id": anubha_id, "rahul_id": rahul_id}


def search(client, trip, **params):
    response = client.get(
        f"/groups/{trip['group']}/expenses", params=params, headers=trip["anubha"]
    )
    return response


def names(response):
    return [expense["description"] for expense in response.json()]


def test_text_search_ignores_case(client, trip):
    assert names(search(client, trip, q="DINNER")) == ["Dinner at Taj"]


def test_percent_sign_in_search_is_not_a_wildcard(client, trip):
    assert names(search(client, trip, q="%")) == ["100% fun park"]
    assert names(search(client, trip, q="_")) == []


def test_filter_by_payer(client, trip):
    response = search(client, trip, paid_by=trip["rahul_id"], sort="oldest")
    assert names(response) == ["Cab to airport", "100% fun park"]


def test_filter_by_amount_range(client, trip):
    response = search(client, trip, min_amount_paise=3000, max_amount_paise=6000, sort="oldest")
    assert names(response) == ["Cab to airport", "Movie tickets"]


def test_filter_by_date_range(client, trip):
    today = datetime.now(timezone.utc).date()
    tomorrow = today + timedelta(days=1)

    assert len(search(client, trip, date_from=today.isoformat()).json()) == 4
    assert len(search(client, trip, date_to=today.isoformat()).json()) == 4  # whole last day counts
    assert search(client, trip, date_from=tomorrow.isoformat()).json() == []


def test_wrong_ranges_are_rejected(client, trip):
    assert search(client, trip, date_from="2026-12-10", date_to="2026-12-01").status_code == 422
    assert search(client, trip, min_amount_paise=500, max_amount_paise=100).status_code == 422


def test_sorting(client, trip):
    assert names(search(client, trip, sort="amount_high"))[0] == "Dinner at Taj"
    assert names(search(client, trip, sort="amount_low"))[0] == "100% fun park"
    assert names(search(client, trip, sort="oldest"))[0] == "Dinner at Taj"
    assert names(search(client, trip, sort="newest"))[0] == "100% fun park"


def test_total_count_header_ignores_pagination(client, trip):
    response = search(client, trip, limit=2)
    assert len(response.json()) == 2
    assert response.headers["x-total-count"] == "4"

    filtered = search(client, trip, paid_by=trip["rahul_id"], limit=1)
    assert filtered.headers["x-total-count"] == "2"


def test_filters_work_together(client, trip):
    response = search(client, trip, paid_by=trip["anubha_id"], q="movie")
    assert names(response) == ["Movie tickets"]


def test_non_members_cannot_search(client, trip):
    response = client.get(f"/groups/{trip['group']}/expenses", headers=trip["outsider"])
    assert response.status_code == 403


def test_group_stats(client, trip):
    stats = client.get(f"/groups/{trip['group']}/stats", headers=trip["anubha"]).json()

    assert stats["total_spent_paise"] == 19500
    assert stats["expense_count"] == 4
    by_user = {m["user_id"]: m for m in stats["members"]}
    assert by_user[trip["anubha_id"]]["paid_paise"] == 15000
    assert by_user[trip["rahul_id"]]["paid_paise"] == 4500
    assert sum(m["share_paise"] for m in stats["members"]) == 19500  # shares add up to the total
    assert stats["largest_expense"]["description"] == "Dinner at Taj"


def test_stats_for_an_empty_group(client, make_user):
    owner, _ = make_user("Anubha", "a@test.com")
    group_id = client.post("/groups", json={"name": "New"}, headers=owner).json()["id"]

    stats = client.get(f"/groups/{group_id}/stats", headers=owner).json()
    assert stats["total_spent_paise"] == 0
    assert stats["expense_count"] == 0
    assert stats["largest_expense"] is None


def test_stats_need_membership(client, trip):
    response = client.get(f"/groups/{trip['group']}/stats", headers=trip["outsider"])
    assert response.status_code == 403
