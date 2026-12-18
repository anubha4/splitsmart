from decimal import Decimal

import httpx
import pytest

from app.services import currency


class FakeResponse:
    def __init__(self, status_code=200, data=None):
        self.status_code = status_code
        self._data = data if data is not None else {}

    def json(self):
        return self._data


@pytest.fixture(autouse=True)
def clear_rate_cache():
    currency._cache.clear()
    yield
    currency._cache.clear()


def fake_api(monkeypatch, response):
    """Replace the real HTTP call. Returns a list that records every call made."""
    calls = []

    def fake_get(url, timeout=None):
        calls.append(url)
        if isinstance(response, Exception):
            raise response
        return response

    monkeypatch.setattr(currency.httpx, "get", fake_get)
    return calls


def test_convert_returns_paise(client, make_user, monkeypatch):
    headers, _ = make_user("Anubha", "a@test.com")
    fake_api(monkeypatch, FakeResponse(200, {"rate": 83.5}))

    response = client.get(
        "/currency/convert", params={"amount": "10", "from_currency": "usd"}, headers=headers
    )

    assert response.status_code == 200
    body = response.json()
    assert body["from_currency"] == "USD"
    assert body["amount_paise"] == 83500  # 10 USD * 83.5 = Rs 835 = 83500 paise


def test_rate_is_cached_so_api_is_called_once(monkeypatch):
    calls = fake_api(monkeypatch, FakeResponse(200, {"rate": 90}))

    currency.get_rate("EUR")
    currency.get_rate("EUR")

    assert len(calls) == 1


def test_same_currency_needs_no_api_call(monkeypatch):
    calls = fake_api(monkeypatch, FakeResponse(200, {"rate": 1}))

    assert currency.get_rate("INR") == Decimal(1)
    assert calls == []


def test_unknown_currency_gives_400(client, make_user, monkeypatch):
    headers, _ = make_user("Anubha", "a@test.com")
    fake_api(monkeypatch, FakeResponse(404, {"message": "not found"}))

    response = client.get(
        "/currency/convert", params={"amount": "10", "from_currency": "ZZZ"}, headers=headers
    )
    assert response.status_code == 400


def test_external_api_down_gives_502(client, make_user, monkeypatch):
    headers, _ = make_user("Anubha", "a@test.com")
    fake_api(monkeypatch, httpx.ConnectError("connection refused"))

    response = client.get(
        "/currency/convert", params={"amount": "10", "from_currency": "USD"}, headers=headers
    )
    assert response.status_code == 502


def test_convert_requires_login(client):
    response = client.get("/currency/convert", params={"amount": "10", "from_currency": "USD"})
    assert response.status_code == 401
