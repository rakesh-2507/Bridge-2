from collections.abc import Generator
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.security import hash_password
from app.db.base import Base
from app.db.dependencies import get_db
from app.main import app
from app.models.identity import User
from app.models.notifications import Notification


@pytest.fixture
def test_db() -> Generator[Session, None, None]:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    testing_session = sessionmaker(bind=engine, autoflush=False, autocommit=False)
    db = testing_session()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def client(
    test_db: Session, monkeypatch: pytest.MonkeyPatch
) -> Generator[TestClient, None, None]:
    monkeypatch.setattr(settings, "jwt_secret_key", "test-only-secret-key-that-is-long-enough")
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "enable_dev_notification_seed", True)

    def override_get_db() -> Generator[Session, None, None]:
        yield test_db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def test_user(test_db: Session) -> User:
    user = User(
        full_name="Notification Test User",
        email="notifications@example.test",
        password_hash=hash_password("Correct-Horse-Battery-42"),
        is_active=True,
    )
    test_db.add(user)
    test_db.commit()
    return user


def _auth_headers(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/v1/auth/login",
        json={
            "email": "notifications@example.test",
            "password": "Correct-Horse-Battery-42",
        },
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_development_seed_creates_three_unread_notifications(
    client: TestClient, test_user: User, test_db: Session
) -> None:
    headers = _auth_headers(client)

    seeded = client.post("/api/v1/notifications/dev-seed", headers=headers)
    assert seeded.status_code == 200
    assert seeded.json() == {"created_count": 3}

    listed = client.get("/api/v1/notifications", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 3
    assert all(item["is_read"] is False for item in listed.json()["items"])

    count = client.get("/api/v1/notifications/unread-count", headers=headers)
    assert count.status_code == 200
    assert count.json() == {"unread_count": 3}

    records = test_db.scalars(
        select(Notification).where(Notification.recipient_user_id == test_user.id)
    ).all()
    assert len(records) == 3


def test_development_seed_replaces_only_its_own_sample_records(
    client: TestClient, test_user: User, test_db: Session
) -> None:
    headers = _auth_headers(client)
    assert client.post("/api/v1/notifications/dev-seed", headers=headers).status_code == 200

    sample = test_db.scalar(
        select(Notification).where(Notification.recipient_user_id == test_user.id)
    )
    assert sample is not None
    sample.is_read = True
    sample.read_at = datetime.now(UTC)
    test_db.commit()

    repeated = client.post("/api/v1/notifications/dev-seed", headers=headers)
    assert repeated.status_code == 200
    assert repeated.json() == {"created_count": 3}

    records = test_db.scalars(
        select(Notification).where(Notification.recipient_user_id == test_user.id)
    ).all()
    assert len(records) == 3
    assert all(not item.is_read and item.read_at is None for item in records)


def test_development_seed_requires_authentication(client: TestClient) -> None:
    response = client.post("/api/v1/notifications/dev-seed")
    assert response.status_code == 401


def test_development_seed_is_hidden_outside_development(
    client: TestClient, test_user: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = _auth_headers(client)
    monkeypatch.setattr(settings, "app_env", "production")

    response = client.post("/api/v1/notifications/dev-seed", headers=headers)
    assert response.status_code == 404
