import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import Base, get_db
from app.main import app


@pytest.fixture()
def client():
    """A test client backed by a fresh in-memory database for every test."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,  # keep one in-memory DB alive for the whole test
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def override_get_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()


@pytest.fixture()
def make_user(client):
    """make_user("Anubha", "a@test.com") -> (auth_headers, user_id)"""

    def _make_user(name, email):
        client.post(
            "/auth/register",
            json={"name": name, "email": email, "password": "password123"},
        )
        token = client.post(
            "/auth/login", data={"username": email, "password": "password123"}
        ).json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        user_id = client.get("/auth/me", headers=headers).json()["id"]
        return headers, user_id

    return _make_user


@pytest.fixture(autouse=True)
def rate_limiting_off_by_default(monkeypatch):
    """Most tests create many users quickly. Rate-limit tests switch it back on."""
    monkeypatch.setattr(settings, "rate_limit_enabled", False)
