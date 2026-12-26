import pytest
from fastapi import HTTPException

from app.config import settings
from app.rate_limit import RateLimiter, limiter


@pytest.fixture()
def limits_on(monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    limiter.reset()
    yield
    limiter.reset()


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_limiter_blocks_after_the_limit_and_recovers_when_the_window_passes(monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    clock = FakeClock()
    small_limiter = RateLimiter(clock=clock)

    for _ in range(3):
        small_limiter.check("key", limit=3, window_seconds=60)

    with pytest.raises(HTTPException) as blocked:
        small_limiter.check("key", limit=3, window_seconds=60)
    assert blocked.value.status_code == 429
    assert blocked.value.headers["Retry-After"] == "60"

    clock.now += 61  # a minute later the old requests no longer count
    small_limiter.check("key", limit=3, window_seconds=60)


def test_different_keys_do_not_affect_each_other(monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_enabled", True)
    small_limiter = RateLimiter(clock=FakeClock())

    small_limiter.check("a", limit=1, window_seconds=60)
    small_limiter.check("b", limit=1, window_seconds=60)  # does not raise


def test_login_is_blocked_after_five_attempts_for_one_account(client, make_user, limits_on):
    # the fixture registered the user before limits were counted per account
    client.post("/auth/register", json={"name": "A", "email": "a@test.com", "password": "password123"})
    attempt = {"username": "a@test.com", "password": "wrong-password"}

    statuses = [client.post("/auth/login", data=attempt).status_code for _ in range(6)]

    assert statuses[:5] == [401] * 5          # wrong password, but still allowed to try
    assert statuses[5] == 429                 # the 6th attempt is blocked
    blocked = client.post("/auth/login", data=attempt)
    assert "retry-after" in blocked.headers


def test_a_blocked_account_does_not_block_other_accounts(client, limits_on):
    for _ in range(6):
        client.post("/auth/login", data={"username": "victim@test.com", "password": "x"})

    other = client.post("/auth/login", data={"username": "other@test.com", "password": "x"})
    assert other.status_code == 401  # normal failure, not 429


def test_registration_is_limited_per_ip(client, limits_on):
    codes = []
    for index in range(6):
        body = {"name": "U", "email": f"user{index}@test.com", "password": "password123"}
        codes.append(client.post("/auth/register", json=body).status_code)

    assert codes == [201] * 5 + [429]
