"""Tests for per-user WhatsApp and Email message templates API and model."""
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
from app.models import User, UserMessageTemplate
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
        name="User Alpha",
        email="alpha.templates@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
    )
    user_b = User(
        name="User Beta",
        email="beta.templates@aiqm.edu",
        password_hash=hash_password("Pass12345!"),
    )
    db_session.add_all([user_a, user_b])
    await db_session.commit()
    await db_session.refresh(user_a)
    await db_session.refresh(user_b)
    return user_a, user_b


@pytest.mark.asyncio
async def test_templates_require_authentication(client: AsyncClient):
    """Unauthenticated requests to /api/v1/templates must return 401."""
    res_list = await client.get("/api/v1/templates")
    assert res_list.status_code == 401

    res_create = await client.post(
        "/api/v1/templates",
        headers=csrf_headers(),
        json={
            "channel": "whatsapp",
            "name": "Intro",
            "body": "Hi {{first_name}}",
        },
    )
    assert res_create.status_code == 401

    fake_id = uuid.uuid4()
    res_patch = await client.patch(
        f"/api/v1/templates/{fake_id}",
        headers=csrf_headers(),
        json={"name": "Updated"},
    )
    assert res_patch.status_code == 401

    res_delete = await client.delete(
        f"/api/v1/templates/{fake_id}",
        headers=csrf_headers(),
    )
    assert res_delete.status_code == 401


@pytest.mark.asyncio
async def test_whatsapp_template_crud_and_subject_coercion(
    client: AsyncClient,
    db_session: AsyncSession,
):
    """WhatsApp templates strip subject to None on create and update."""
    user_a, _ = await _create_users(db_session)
    headers = auth_headers(user_a)

    # Create WhatsApp template even if caller sends subject -> coerced to None
    res_create = await client.post(
        "/api/v1/templates",
        headers=headers,
        json={
            "channel": "whatsapp",
            "name": "  Intro Ping  ",
            "subject": "Should be ignored",
            "body": "  Hi {{first_name}}, welcome to {{course}}!  ",
        },
    )
    assert res_create.status_code == 201
    created = res_create.json()
    assert created["user_id"] == str(user_a.id)
    assert created["channel"] == "whatsapp"
    assert created["name"] == "Intro Ping"
    assert created["subject"] is None
    assert created["body"] == "Hi {{first_name}}, welcome to {{course}}!"

    tpl_id = created["id"]

    # List filtered by whatsapp
    res_list = await client.get("/api/v1/templates?channel=whatsapp", headers=headers)
    assert res_list.status_code == 200
    data = res_list.json()
    assert data["total"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["id"] == tpl_id
    assert data["items"][0]["subject"] is None

    # Update WhatsApp template with subject -> still remains None
    res_patch = await client.patch(
        f"/api/v1/templates/{tpl_id}",
        headers=headers,
        json={
            "name": "Intro Ping v2",
            "subject": "Ignored on patch",
            "body": "Hello {{name}} ({{lead_id}})",
        },
    )
    assert res_patch.status_code == 200
    updated = res_patch.json()
    assert updated["name"] == "Intro Ping v2"
    assert updated["subject"] is None
    assert updated["body"] == "Hello {{name}} ({{lead_id}})"

    # Delete
    res_del = await client.delete(f"/api/v1/templates/{tpl_id}", headers=headers)
    assert res_del.status_code == 200
    assert res_del.json()["id"] == tpl_id

    res_list_after = await client.get("/api/v1/templates?channel=whatsapp", headers=headers)
    assert res_list_after.status_code == 200
    assert res_list_after.json() == {"items": [], "total": 0}


@pytest.mark.asyncio
async def test_email_template_crud_and_ordering(
    client: AsyncClient,
    db_session: AsyncSession,
):
    """Email templates preserve subject, filter by channel, and order by updated_at desc, name asc."""
    user_a, _ = await _create_users(db_session)
    headers = auth_headers(user_a)

    res_1 = await client.post(
        "/api/v1/templates",
        headers=headers,
        json={
            "channel": "email",
            "name": "Brochure Mail",
            "subject": "Program Brochure for {{first_name}}",
            "body": "Hi {{first_name}},\nPlease find details for {{course}}.",
        },
    )
    assert res_1.status_code == 201
    t1 = res_1.json()
    assert t1["channel"] == "email"
    assert t1["subject"] == "Program Brochure for {{first_name}}"

    # Seed two templates with identical updated_at to verify tie-break name asc and desc updated_at
    same_ts = datetime.now(timezone.utc) + timedelta(minutes=5)
    tpl_z = UserMessageTemplate(
        user_id=user_a.id,
        channel="email",
        name="Zebra Followup",
        subject="Sub Z",
        body="Body Z",
        created_at=same_ts,
        updated_at=same_ts,
    )
    tpl_a = UserMessageTemplate(
        user_id=user_a.id,
        channel="email",
        name="Alpha Followup",
        subject="Sub A",
        body="Body A",
        created_at=same_ts,
        updated_at=same_ts,
    )
    tpl_wa = UserMessageTemplate(
        user_id=user_a.id,
        channel="whatsapp",
        name="WA Ping",
        subject=None,
        body="Ping {{first_name}}",
        created_at=same_ts,
        updated_at=same_ts,
    )
    db_session.add_all([tpl_z, tpl_a, tpl_wa])
    await db_session.commit()

    res_email_list = await client.get("/api/v1/templates?channel=email", headers=headers)
    assert res_email_list.status_code == 200
    email_data = res_email_list.json()
    assert email_data["total"] == 3
    assert [item["name"] for item in email_data["items"]] == [
        "Alpha Followup",
        "Zebra Followup",
        "Brochure Mail",
    ]

    # Switching email -> whatsapp via PATCH clears existing subject
    res_switch = await client.patch(
        f"/api/v1/templates/{t1['id']}",
        headers=headers,
        json={"channel": "whatsapp"},
    )
    assert res_switch.status_code == 200
    switched = res_switch.json()
    assert switched["channel"] == "whatsapp"
    assert switched["subject"] is None


@pytest.mark.asyncio
async def test_cross_user_isolation_returns_404(
    client: AsyncClient,
    db_session: AsyncSession,
):
    """Users can only list, update, and delete their own templates; others get 404."""
    user_a, user_b = await _create_users(db_session)
    headers_a = auth_headers(user_a)
    headers_b = auth_headers(user_b)

    res_create = await client.post(
        "/api/v1/templates",
        headers=headers_a,
        json={
            "channel": "email",
            "name": "Private A",
            "subject": "Secret",
            "body": "Only A owns this",
        },
    )
    assert res_create.status_code == 201
    tpl_id = res_create.json()["id"]

    # User B lists templates -> empty
    res_b_list = await client.get("/api/v1/templates", headers=headers_b)
    assert res_b_list.status_code == 200
    assert res_b_list.json() == {"items": [], "total": 0}

    # User B cannot PATCH or DELETE User A's template -> 404
    res_b_patch = await client.patch(
        f"/api/v1/templates/{tpl_id}",
        headers=headers_b,
        json={"name": "Hijacked"},
    )
    assert res_b_patch.status_code == 404

    res_b_del = await client.delete(
        f"/api/v1/templates/{tpl_id}",
        headers=headers_b,
    )
    assert res_b_del.status_code == 404

    # Missing UUID also returns 404
    missing_id = uuid.uuid4()
    assert (
        await client.patch(
            f"/api/v1/templates/{missing_id}",
            headers=headers_a,
            json={"name": "Missing"},
        )
    ).status_code == 404
    assert (
        await client.delete(
            f"/api/v1/templates/{missing_id}",
            headers=headers_a,
        )
    ).status_code == 404


@pytest.mark.asyncio
async def test_validation_rejects_blank_fields_and_invalid_inputs(
    client: AsyncClient,
    db_session: AsyncSession,
):
    """Blank name/body, unknown fields, and invalid channels return 422."""
    user_a, _ = await _create_users(db_session)
    headers = auth_headers(user_a)

    # Blank name
    res_blank_name = await client.post(
        "/api/v1/templates",
        headers=headers,
        json={"channel": "whatsapp", "name": "   ", "body": "Hello"},
    )
    assert res_blank_name.status_code == 422

    # Blank body
    res_blank_body = await client.post(
        "/api/v1/templates",
        headers=headers,
        json={"channel": "email", "name": "Valid", "subject": "Sub", "body": " \n\t "},
    )
    assert res_blank_body.status_code == 422

    # Invalid channel
    res_bad_channel = await client.post(
        "/api/v1/templates",
        headers=headers,
        json={"channel": "sms", "name": "Valid", "body": "Hello"},
    )
    assert res_bad_channel.status_code == 422

    # Extra unknown field forbidden
    res_extra = await client.post(
        "/api/v1/templates",
        headers=headers,
        json={
            "channel": "whatsapp",
            "name": "Valid",
            "body": "Hello",
            "user_id": str(uuid.uuid4()),
        },
    )
    assert res_extra.status_code == 422

    # Create valid template, then test invalid PATCH payloads
    res_ok = await client.post(
        "/api/v1/templates",
        headers=headers,
        json={"channel": "email", "name": "Valid", "subject": "Sub", "body": "Hello"},
    )
    assert res_ok.status_code == 201
    tpl_id = res_ok.json()["id"]

    assert (
        await client.patch(
            f"/api/v1/templates/{tpl_id}",
            headers=headers,
            json={"name": "   "},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"/api/v1/templates/{tpl_id}",
            headers=headers,
            json={"body": ""},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"/api/v1/templates/{tpl_id}",
            headers=headers,
            json={"name": None},
        )
    ).status_code == 422
    assert (
        await client.patch(
            f"/api/v1/templates/{tpl_id}",
            headers=headers,
            json={"unknown_field": "nope"},
        )
    ).status_code == 422

    # Invalid query filter
    res_bad_query = await client.get("/api/v1/templates?channel=sms", headers=headers)
    assert res_bad_query.status_code == 422
