import logging

from sqlalchemy.exc import OperationalError

from app.database import get_db
from app.main import app


def test_every_response_has_a_request_id(client):
    response = client.get("/health")
    assert len(response.headers["x-request-id"]) > 0


def test_a_safe_incoming_request_id_is_reused(client):
    response = client.get("/health", headers={"X-Request-ID": "demo-123"})
    assert response.headers["x-request-id"] == "demo-123"


def test_an_unsafe_request_id_is_replaced(client):
    response = client.get("/health", headers={"X-Request-ID": "bad id with spaces!"})
    assert response.headers["x-request-id"] != "bad id with spaces!"


def test_requests_are_logged_with_details(client, make_user, caplog):
    headers, _ = make_user("Anubha", "a@test.com")
    with caplog.at_level(logging.INFO, logger="splitsmart.request"):
        client.get("/auth/me", headers=headers)

    # caplog also holds the requests made while setting up, so look at the last one
    record = [r for r in caplog.records if r.name == "splitsmart.request"][-1]
    assert record.fields["method"] == "GET"
    assert record.fields["path"] == "/auth/me"
    assert record.fields["status"] == 200
    assert "duration_ms" in record.fields
    assert "request_id" in record.fields


def test_the_log_never_contains_the_request_body_or_query(client, caplog):
    with caplog.at_level(logging.INFO, logger="splitsmart.request"):
        client.post("/auth/login", data={"username": "secret@test.com", "password": "hunter2hunter2"})

    logged = " ".join(str(r.__dict__) for r in caplog.records)
    assert "hunter2hunter2" not in logged
    assert "secret@test.com" not in logged


def test_readiness_check_reports_a_working_database(client):
    response = client.get("/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}


def test_readiness_check_returns_503_when_the_database_is_down(client):
    class BrokenSession:
        def execute(self, *args, **kwargs):
            raise OperationalError("SELECT 1", {}, Exception("database is down"))

    def broken_db():
        yield BrokenSession()

    app.dependency_overrides[get_db] = broken_db
    response = client.get("/health/ready")

    assert response.status_code == 503
