"""Tests for per-user saved Email Lists API and model."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import get_db
from app.core.security import create_access_token, generate_csrf_token, hash_password
from app.main import app
from app.models import User, UserEmailList
from tests.test_db_utils import (
    create_test_engine,
    setup_test_database,
    teardown_test_database,
)


@pytest_asyncio.fixture(scope="function")
async def db_session():
    """Isolated test database session supporting SQLite and PostgreSQL."""
    engine = create_test_engine()
    await setup_test_database(engine)

    session_maker = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
    async with session_maker() as session:
        yield session

    await teardown_test_database(engine)
    await engine.dispose()


@pytest_asyncio.fixture(scope="function")
async def client(db_session: AsyncSession):
    """HTTP client with get_db overridden to test session."""

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
        yield ac
    app.dependency_overrides.pop(get_db, None)


def auth_headers(user: User) -> dict:
    token = create_access_token(
        subject=str(user.id),
        token_version=getattr(user, "token_version", 1) or 1,
    )
    csrf = generate_csrf_token()
    return {
        "Origin": "http://localhost:5173",
        "Cookie": f"{settings.AUTH_COOKIE_NAME}={token}; {settings.CSRF_COOKIE_NAME}={csrf}",
        settings.CSRF_HEADER_NAME: csrf,
    }


def csrf_headers() -> dict:
    csrf = generate_csrf_token()
    return {
        "Origin": "http://localhost:5173",
        "Cookie": f"{settings.CSRF_COOKIE_NAME}={csrf}",
        settings.CSRF_HEADER_NAME: csrf,
    }


async def _create_users(db_session: AsyncSession) -> tuple[User, User]:
    user_a = User(
        name="List Owner A",
        email="owner.a.lists@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
    )
    user_b = User(
        name="List Owner B",
        email="owner.b.lists@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
    )
    db_session.add_all([user_a, user_b])
    await db_session.commit()
    await db_session.refresh(user_a)
    await db_session.refresh(user_b)
    return user_a, user_b


@pytest.mark.asyncio
async def test_email_lists_require_authentication(client: AsyncClient):
    """Unauthenticated requests to /api/v1/email-lists must return 401."""
    assert (await client.get("/api/v1/email-lists")).status_code == 401

    assert (
        await client.post(
            "/api/v1/email-lists",
            headers=csrf_headers(),
            json={"name": "Batch 1", "emails": ["student@example.com"]},
        )
    ).status_code == 401

    fake_id = uuid.uuid4()
    assert (
        await client.patch(
            f"/api/v1/email-lists/{fake_id}",
            headers=csrf_headers(),
            json={"name": "Updated"},
        )
    ).status_code == 401

    assert (
        await client.delete(
            f"/api/v1/email-lists/{fake_id}",
            headers=csrf_headers(),
        )
    ).status_code == 401


@pytest.mark.asyncio
async def test_email_list_crud_dedup_and_ordering(
    client: AsyncClient,
    db_session: AsyncSession,
):
    """Create, deduplicate emails preserving order, list ordered, update, and delete."""
    user_a, _ = await _create_users(db_session)
    headers = auth_headers(user_a)

    res_create = await client.post(
        "/api/v1/email-lists",
        headers=headers,
        json={
            "name": "  MBA Prospects  ",
            "emails": [
                "Alice@Example.com",
                "bob@example.com",
                "alice@example.com",
                "CAROL@EXAMPLE.ORG",
                "Bob@Example.Com",
            ],
        },
    )
    assert res_create.status_code == 201
    created = res_create.json()
    assert created["user_id"] == str(user_a.id)
    assert created["name"] == "MBA Prospects"
    assert created["emails"] == [
        "alice@example.com",
        "bob@example.com",
        "carol@example.org",
    ]
    list_id = created["id"]

    # Add two lists with identical future updated_at to verify updated_at desc, name asc
    same_ts = datetime.now(timezone.utc) + timedelta(minutes=5)
    db_session.add_all(
        [
            UserEmailList(
                user_id=user_a.id,
                name="Zeta Cohort",
                emails=["zeta@example.com"],
                created_at=same_ts,
                updated_at=same_ts,
            ),
            UserEmailList(
                user_id=user_a.id,
                name="Alpha Cohort",
                emails=["alpha@example.com"],
                created_at=same_ts,
                updated_at=same_ts,
            ),
        ]
    )
    await db_session.commit()

    res_list = await client.get("/api/v1/email-lists", headers=headers)
    assert res_list.status_code == 200
    data = res_list.json()
    assert data["total"] == 3
    assert [item["name"] for item in data["items"]] == [
        "Alpha Cohort",
        "Zeta Cohort",
        "MBA Prospects",
    ]

    # Update name and emails (deduplicating again)
    res_patch = await client.patch(
        f"/api/v1/email-lists/{list_id}",
        headers=headers,
        json={
            "name": "MBA Enrolled",
            "emails": ["Dana@Example.com", "dana@example.com", "erin@example.com"],
        },
    )
    assert res_patch.status_code == 200
    updated = res_patch.json()
    assert updated["name"] == "MBA Enrolled"
    assert updated["emails"] == ["dana@example.com", "erin@example.com"]

    # Delete list
    res_del = await client.delete(f"/api/v1/email-lists/{list_id}", headers=headers)
    assert res_del.status_code == 200
    del_data = res_del.json()
    assert del_data["email_list_id"] == list_id

    res_list_after = await client.get("/api/v1/email-lists", headers=headers)
    assert res_list_after.status_code == 200
    assert res_list_after.json()["total"] == 2


@pytest.mark.asyncio
async def test_email_list_cross_user_isolation_returns_404(
    client: AsyncClient,
    db_session: AsyncSession,
):
    """Users only see and modify their own email lists; others receive 404."""
    user_a, user_b = await _create_users(db_session)
    headers_a = auth_headers(user_a)
    headers_b = auth_headers(user_b)

    res_create = await client.post(
        "/api/v1/email-lists",
        headers=headers_a,
        json={"name": "User A Private", "emails": ["one@example.com"]},
    )
    assert res_create.status_code == 201
    list_id = res_create.json()["id"]

    # User B sees empty list
    res_b_list = await client.get("/api/v1/email-lists", headers=headers_b)
    assert res_b_list.status_code == 200
    assert res_b_list.json() == {"items": [], "total": 0}

    # User B gets 404 on PATCH and DELETE
    assert (
        await client.patch(
            f"/api/v1/email-lists/{list_id}",
            headers=headers_b,
            json={"name": "Hijack"},
        )
    ).status_code == 404
    assert (
        await client.delete(
            f"/api/v1/email-lists/{list_id}",
            headers=headers_b,
        )
    ).status_code == 404

    # Missing UUID returns 404
    missing_id = uuid.uuid4()
    assert (
        await client.patch(
            f"/api/v1/email-lists/{missing_id}",
            headers=headers_a,
            json={"name": "Missing"},
        )
    ).status_code == 404
    assert (
        await client.delete(
            f"/api/v1/email-lists/{missing_id}",
            headers=headers_a,
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_email_list_validation_rejects_invalid_and_empty_inputs(
    client: AsyncClient,
    db_session: AsyncSession,
):
    """Invalid emails, empty lists, blank names, null fields, and extra fields return 422."""
    user_a, _ = await _create_users(db_session)
    headers = auth_headers(user_a)

    # Blank name
    assert (
        await client.post(
            "/api/v1/email-lists",
            headers=headers,
            json={"name": "   ", "emails": ["valid@example.com"]},
        )
    ).status_code == 422

    # Empty emails list
    assert (
        await client.post(
            "/api/v1/email-lists",
            headers=headers,
            json={"name": "Empty", "emails": []},
        )
    ).status_code == 422

    # Invalid email address
    assert (
        await client.post(
            "/api/v1/email-lists",
            headers=headers,
            json={"name": "Bad Email", "emails": ["not-an-email"]},
        )
    ).status_code == 422

    # Extra unknown field
    assert (
        await client.post(
            "/api/v1/email-lists",
            headers=headers,
            json={
                "name": "Extra",
                "emails": ["valid@example.com"],
                "user_id": str(uuid.uuid4()),
            },
        )
    ).status_code == 422

    # Create valid list then test invalid PATCH
    res_ok = await client.post(
        "/api/v1/email-lists",
        headers=headers,
        json={"name": "Valid List", "emails": ["valid@example.com"]},
    )
    assert res_ok.status_code == 201
    list_id = res_ok.json()["id"]

    assert (
        await client.patch(
            f"/api/v1/email-lists/{list_id}",
            headers=headers,
            json={"name": "   "},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"/api/v1/email-lists/{list_id}",
            headers=headers,
            json={"name": None},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"/api/v1/email-lists/{list_id}",
            headers=headers,
            json={"emails": []},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"/api/v1/email-lists/{list_id}",
            headers=headers,
            json={"emails": None},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"/api/v1/email-lists/{list_id}",
            headers=headers,
            json={"emails": ["bad-email"]},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"/api/v1/email-lists/{list_id}",
            headers=headers,
            json={"unknown_field": 123},
        )
    ).status_code == 422
