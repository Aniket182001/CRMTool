"""Tests for Phase 3.1 & Phase 8.2: cookie authentication, token_version, CSRF, Origin, and memberships."""
import uuid
from datetime import timedelta

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.core.database import get_db
from app.core.security import (
    create_access_token,
    decode_access_token,
    generate_csrf_token,
    hash_password,
    verify_csrf_tokens,
    verify_password,
)
from app.main import app
from app.models import MembershipStatus, Organization, OrganizationMembership, OrgRole, User
from tests.test_db_utils import (
    create_test_engine,
    get_test_database_url,
    setup_test_database,
    teardown_test_database,
)

TEST_DB_URL = get_test_database_url()
TRUSTED_ORIGIN = "http://localhost:5173"


# ---------------------------------------------------------------------------
# Fixtures & helpers
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture(scope="function")
async def db_session():
    """Isolated test database session supporting SQLite (default) and PostgreSQL."""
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
    """HTTP test client with get_db overridden to the test session."""

    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://localhost") as ac:
        yield ac
    app.dependency_overrides.pop(get_db, None)


@pytest_asyncio.fixture(scope="function")
async def active_user(db_session: AsyncSession) -> User:
    """Persist a single active user with a known password."""
    user = User(
        id=uuid.uuid4(),
        name="Test User",
        email="testuser@example.com",
        password_hash=hash_password("Str0ngPass!"),
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest_asyncio.fixture(scope="function")
async def inactive_user(db_session: AsyncSession) -> User:
    """Persist an inactive user (is_active=False)."""
    user = User(
        id=uuid.uuid4(),
        name="Inactive User",
        email="inactive@example.com",
        password_hash=hash_password("Str0ngPass!"),
        is_active=False,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


@pytest_asyncio.fixture(scope="function")
async def null_hash_user(db_session: AsyncSession) -> User:
    """Persist a user whose password_hash is NULL (invitation-pending state)."""
    user = User(
        id=uuid.uuid4(),
        name="No Password User",
        email="nohash@example.com",
        password_hash=None,
        is_active=True,
    )
    db_session.add(user)
    await db_session.commit()
    await db_session.refresh(user)
    return user


async def _csrf_headers(client: AsyncClient, origin: str = TRUSTED_ORIGIN) -> dict:
    """Bootstrap a signed CSRF cookie via GET /auth/csrf and return unsafe request headers."""
    r = await client.get("/api/v1/auth/csrf")
    assert r.status_code == 200
    csrf_token = r.json()["csrf_token"]
    return {
        "Origin": origin,
        settings.CSRF_HEADER_NAME: csrf_token,
    }


async def _login_with_csrf(
    client: AsyncClient,
    email: str,
    password: str,
    origin: str = TRUSTED_ORIGIN,
):
    """Perform full browser-equivalent CSRF bootstrap + POST /auth/login."""
    headers = await _csrf_headers(client, origin=origin)
    return await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password},
        headers=headers,
    )


# ---------------------------------------------------------------------------
# Unit tests: security helpers
# ---------------------------------------------------------------------------


def test_hash_password_returns_string():
    h = hash_password("ValidPass1!")
    assert isinstance(h, str)
    assert len(h) > 20


def test_hash_password_too_short_raises():
    with pytest.raises(ValueError):
        hash_password("short")


def test_hash_password_too_long_raises():
    with pytest.raises(ValueError):
        hash_password("x" * 129)


def test_verify_password_correct():
    h = hash_password("CorrectHorse99!")
    assert verify_password("CorrectHorse99!", h) is True


def test_verify_password_wrong():
    h = hash_password("CorrectHorse99!")
    assert verify_password("WrongPassword!", h) is False


def test_verify_password_none_hash_returns_false():
    assert verify_password("anypassword", None) is False


def test_create_and_decode_access_token():
    subject = str(uuid.uuid4())
    token = create_access_token(subject=subject, token_version=3)
    decoded_sub, decoded_tv = decode_access_token(token)
    assert decoded_sub == subject
    assert decoded_tv == 3


def test_decode_expired_token_raises_401():
    from fastapi import HTTPException

    subject = str(uuid.uuid4())
    token = create_access_token(subject=subject, expires_delta=timedelta(seconds=-1))
    with pytest.raises(HTTPException) as exc_info:
        decode_access_token(token)
    assert exc_info.value.status_code == 401


def test_decode_tampered_token_raises_401():
    from fastapi import HTTPException

    subject = str(uuid.uuid4())
    token = create_access_token(subject=subject)
    tampered = token[:-4] + ("AAAA" if not token.endswith("AAAA") else "BBBB")
    with pytest.raises(HTTPException) as exc_info:
        decode_access_token(tampered)
    assert exc_info.value.status_code == 401


def test_signed_csrf_token_generation_and_verification():
    token = generate_csrf_token()
    assert "." in token
    assert verify_csrf_tokens(token, token) is True
    assert verify_csrf_tokens(token, "mismatch") is False
    assert verify_csrf_tokens(None, token) is False
    assert verify_csrf_tokens(token, None) is False
    assert verify_csrf_tokens("unsignedrandomtoken123456", "unsignedrandomtoken123456") is False
    nonce, sig = token.split(".")
    forged = f"{nonce}.{'0' * len(sig)}"
    assert verify_csrf_tokens(forged, forged) is False


# ---------------------------------------------------------------------------
# Integration tests: /api/v1/auth/csrf & /api/v1/auth/login
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_login_success_sets_httponly_and_csrf_cookies(
    client: AsyncClient, active_user: User
):
    csrf_resp = await client.get("/api/v1/auth/csrf")
    assert csrf_resp.status_code == 200
    pre_csrf = csrf_resp.json()["csrf_token"]
    assert csrf_resp.cookies.get(settings.CSRF_COOKIE_NAME) == pre_csrf

    response = await client.post(
        "/api/v1/auth/login",
        json={"email": active_user.email, "password": "Str0ngPass!"},
        headers={
            "Origin": TRUSTED_ORIGIN,
            settings.CSRF_HEADER_NAME: pre_csrf,
        },
    )
    assert response.status_code == 200
    data = response.json()
    assert data["authenticated"] is True
    assert "access_token" not in data
    assert "csrf_token" in data
    assert data["csrf_token"] != pre_csrf  # Rotated on login
    assert data["user"]["email"] == active_user.email
    assert data["user"]["memberships"] == []

    set_cookie_headers = response.headers.get_list("set-cookie")
    auth_cookie_hdr = next(h for h in set_cookie_headers if h.startswith(f"{settings.AUTH_COOKIE_NAME}="))
    assert "HttpOnly" in auth_cookie_hdr
    assert "SameSite=lax" in auth_cookie_hdr or "SameSite=Lax" in auth_cookie_hdr
    assert f"Path={settings.AUTH_COOKIE_PATH}" in auth_cookie_hdr
    assert response.cookies.get(settings.AUTH_COOKIE_NAME) is not None


@pytest.mark.asyncio
async def test_login_password_hash_not_in_response(client: AsyncClient, active_user: User):
    response = await _login_with_csrf(client, active_user.email, "Str0ngPass!")
    assert "password_hash" not in response.text
    assert "password" not in response.text


@pytest.mark.asyncio
async def test_login_wrong_password_returns_401(client: AsyncClient, active_user: User):
    response = await _login_with_csrf(client, active_user.email, "WrongPassword!")
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"


@pytest.mark.asyncio
async def test_login_unknown_email_returns_401(client: AsyncClient):
    response = await _login_with_csrf(client, "nobody@example.com", "AnyPassword1!")
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"


@pytest.mark.asyncio
async def test_login_inactive_user_returns_401(client: AsyncClient, inactive_user: User):
    response = await _login_with_csrf(client, inactive_user.email, "Str0ngPass!")
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"


@pytest.mark.asyncio
async def test_login_null_password_hash_returns_401(client: AsyncClient, null_hash_user: User):
    response = await _login_with_csrf(client, null_hash_user.email, "Str0ngPass!")
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"


@pytest.mark.asyncio
async def test_login_error_responses_are_identical(
    client: AsyncClient,
    active_user: User,
    inactive_user: User,
    null_hash_user: User,
):
    """All auth failure paths must return the same detail string."""
    cases = [
        {"email": "nobody@example.com", "password": "Anything1!"},
        {"email": active_user.email, "password": "WrongPass99!"},
        {"email": inactive_user.email, "password": "Str0ngPass!"},
        {"email": null_hash_user.email, "password": "Str0ngPass!"},
    ]
    details = []
    for body in cases:
        r = await _login_with_csrf(client, body["email"], body["password"])
        assert r.status_code == 401
        details.append(r.json()["detail"])
    assert len(set(details)) == 1, "All failure paths must return the same detail"


# ---------------------------------------------------------------------------
# Integration tests: /api/v1/auth/me, cookie-only auth & membership discovery
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_me_returns_user_profile_via_cookie_only(client: AsyncClient, active_user: User):
    login_r = await _login_with_csrf(client, active_user.email, "Str0ngPass!")
    assert login_r.status_code == 200

    me_r = await client.get("/api/v1/auth/me")
    assert me_r.status_code == 200
    data = me_r.json()
    assert data["email"] == active_user.email
    assert data["name"] == active_user.name
    assert data["is_active"] is True
    assert data["memberships"] == []
    assert "password_hash" not in data
    assert "password" not in me_r.text


@pytest.mark.asyncio
async def test_bearer_only_request_rejected_under_strict_cookie_auth(
    client: AsyncClient, active_user: User
):
    """Authorization: Bearer header without HttpOnly cookie must be rejected with 401."""
    jwt_token = create_access_token(subject=str(active_user.id), token_version=active_user.token_version)
    response = await client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {jwt_token}"},
    )
    assert response.status_code == 401
    assert response.json()["detail"] == "Could not validate credentials"


@pytest.mark.asyncio
async def test_me_without_token_returns_401(client: AsyncClient):
    response = await client.get("/api/v1/auth/me")
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_me_with_invalid_cookie_token_returns_401(client: AsyncClient):
    response = await client.get(
        "/api/v1/auth/me",
        headers={"Cookie": f"{settings.AUTH_COOKIE_NAME}=totally.invalid.token"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_me_membership_discovery_zero_one_multiple_and_suspended(
    client: AsyncClient, db_session: AsyncSession
):
    """/auth/me exposes only active memberships belonging to the current user."""
    user = User(
        id=uuid.uuid4(),
        name="Multi Org User",
        email="multiorg@example.com",
        password_hash=hash_password("Str0ngPass!"),
        is_active=True,
    )
    other_user = User(
        id=uuid.uuid4(),
        name="Other User",
        email="otherorguser@example.com",
        password_hash=hash_password("Str0ngPass!"),
        is_active=True,
    )
    org1 = Organization(name="Alpha Academy", slug="alpha-acad")
    org2 = Organization(name="Beta Institute", slug="beta-inst")
    org_susp = Organization(name="Suspended Org", slug="susp-org")
    org_other = Organization(name="Private Org", slug="priv-org")
    db_session.add_all([user, other_user, org1, org2, org_susp, org_other])
    await db_session.commit()

    # Zero active memberships initially (plus unrelated user membership)
    db_session.add(
        OrganizationMembership(
            organization_id=org_other.id,
            user_id=other_user.id,
            role=OrgRole.ADMIN.value,
            status=MembershipStatus.ACTIVE.value,
        )
    )
    db_session.add(
        OrganizationMembership(
            organization_id=org_susp.id,
            user_id=user.id,
            role=OrgRole.ADMIN.value,
            status=MembershipStatus.SUSPENDED.value,
        )
    )
    await db_session.commit()

    jwt_cookie = create_access_token(subject=str(user.id), token_version=user.token_version)
    r0 = await client.get(
        "/api/v1/auth/me",
        headers={"Cookie": f"{settings.AUTH_COOKIE_NAME}={jwt_cookie}"},
    )
    assert r0.status_code == 200
    assert r0.json()["memberships"] == []

    # Add 1 active ADMIN membership
    db_session.add(
        OrganizationMembership(
            organization_id=org1.id,
            user_id=user.id,
            role=OrgRole.ADMIN.value,
            status=MembershipStatus.ACTIVE.value,
        )
    )
    await db_session.commit()

    r1 = await client.get(
        "/api/v1/auth/me",
        headers={"Cookie": f"{settings.AUTH_COOKIE_NAME}={jwt_cookie}"},
    )
    assert r1.status_code == 200
    m1 = r1.json()["memberships"]
    assert len(m1) == 1
    assert set(m1[0].keys()) == {"organization_id", "organization_name", "role", "is_active"}
    assert m1[0] == {
        "organization_id": str(org1.id),
        "organization_name": "Alpha Academy",
        "role": "ADMIN",
        "is_active": True,
    }

    # Add 2nd active MEMBER membership
    db_session.add(
        OrganizationMembership(
            organization_id=org2.id,
            user_id=user.id,
            role=OrgRole.MEMBER.value,
            status=MembershipStatus.ACTIVE.value,
        )
    )
    await db_session.commit()

    r2 = await client.get(
        "/api/v1/auth/me",
        headers={"Cookie": f"{settings.AUTH_COOKIE_NAME}={jwt_cookie}"},
    )
    assert r2.status_code == 200
    m2 = r2.json()["memberships"]
    assert [item["organization_name"] for item in m2] == ["Alpha Academy", "Beta Institute"]
    assert [item["role"] for item in m2] == ["ADMIN", "MEMBER"]


# ---------------------------------------------------------------------------
# Logout & token_version invalidation tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_logout_increments_token_version_clears_cookies_and_revokes_all_tokens(
    client: AsyncClient, active_user: User, db_session: AsyncSession
):
    """Logout clears cookies, increments token_version, and rejects pre-logout tokens everywhere."""
    # Simulate two active sessions ("device 1" and "device 2") before logout
    login1 = await _login_with_csrf(client, active_user.email, "Str0ngPass!")
    assert login1.status_code == 200
    copied_token_device1 = login1.cookies.get(settings.AUTH_COOKIE_NAME)
    copied_csrf_device1 = login1.json()["csrf_token"]

    # Second login on another device also succeeds with token_version=1
    client.cookies.clear()
    login2 = await _login_with_csrf(client, active_user.email, "Str0ngPass!")
    assert login2.status_code == 200
    copied_token_device2 = login2.cookies.get(settings.AUTH_COOKIE_NAME)
    csrf2 = login2.json()["csrf_token"]

    # Both copied tokens currently authenticate /me
    me1 = await client.get(
        "/api/v1/auth/me",
        headers={"Cookie": f"{settings.AUTH_COOKIE_NAME}={copied_token_device1}"},
    )
    assert me1.status_code == 200

    # Logout from device 2
    logout_r = await client.post(
        "/api/v1/auth/logout",
        headers={
            "Origin": TRUSTED_ORIGIN,
            settings.CSRF_HEADER_NAME: csrf2,
        },
    )
    assert logout_r.status_code == 200
    assert logout_r.json()["message"] == "Logged out successfully"

    # Verify Set-Cookie deletion headers present
    cleared_headers = "\n".join(logout_r.headers.get_list("set-cookie"))
    assert f"{settings.AUTH_COOKIE_NAME}=" in cleared_headers
    assert f"{settings.CSRF_COOKIE_NAME}=" in cleared_headers
    assert "Max-Age=0" in cleared_headers

    # Verify DB token_version incremented
    await db_session.refresh(active_user)
    assert active_user.token_version == 2

    # Replay of copied device 1 AND device 2 cookies must fail with 401
    replay1 = await client.get(
        "/api/v1/auth/me",
        headers={"Cookie": f"{settings.AUTH_COOKIE_NAME}={copied_token_device1}"},
    )
    assert replay1.status_code == 401

    replay2 = await client.get(
        "/api/v1/auth/me",
        headers={"Cookie": f"{settings.AUTH_COOKIE_NAME}={copied_token_device2}"},
    )
    assert replay2.status_code == 401

    # Re-login issues token_version=2 and works cleanly
    client.cookies.clear()
    relogin = await _login_with_csrf(client, active_user.email, "Str0ngPass!")
    assert relogin.status_code == 200
    assert (await client.get("/api/v1/auth/me")).status_code == 200


# ---------------------------------------------------------------------------
# CSRF, Trusted Origin, TrustedHost & CORS enforcement tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_csrf_protection_enforced_on_login_logout_and_mutations(
    client: AsyncClient, active_user: User
):
    # 1. Login without CSRF cookie/header -> 403
    r_no_csrf = await client.post(
        "/api/v1/auth/login",
        json={"email": active_user.email, "password": "Str0ngPass!"},
        headers={"Origin": TRUSTED_ORIGIN},
    )
    assert r_no_csrf.status_code == 403
    assert "CSRF" in r_no_csrf.json()["detail"]

    # 2. Login with unsigned random matching cookie/header -> 403
    r_unsigned = await client.post(
        "/api/v1/auth/login",
        json={"email": active_user.email, "password": "Str0ngPass!"},
        headers={
            "Origin": TRUSTED_ORIGIN,
            "Cookie": f"{settings.CSRF_COOKIE_NAME}=plain_unsigned_nonce_1234567890",
            settings.CSRF_HEADER_NAME: "plain_unsigned_nonce_1234567890",
        },
    )
    assert r_unsigned.status_code == 403

    # 3. Login with valid signed CSRF, mismatched header -> 403
    csrf_tok = generate_csrf_token()
    other_tok = generate_csrf_token()
    r_mismatch = await client.post(
        "/api/v1/auth/login",
        json={"email": active_user.email, "password": "Str0ngPass!"},
        headers={
            "Origin": TRUSTED_ORIGIN,
            "Cookie": f"{settings.CSRF_COOKIE_NAME}={csrf_tok}",
            settings.CSRF_HEADER_NAME: other_tok,
        },
    )
    assert r_mismatch.status_code == 403

    # 4. Login with valid signed CSRF -> 200; Logout without header -> 403
    login_r = await _login_with_csrf(client, active_user.email, "Str0ngPass!")
    assert login_r.status_code == 200

    logout_no_header = await client.post(
        "/api/v1/auth/logout",
        headers={"Origin": TRUSTED_ORIGIN},
    )
    assert logout_no_header.status_code == 403


@pytest.mark.asyncio
async def test_origin_referer_trusted_host_and_cors_validation(
    client: AsyncClient, active_user: User
):
    csrf_tok = generate_csrf_token()

    # 1. Missing Origin and Referer on unsafe request -> 403 (even with valid CSRF!)
    r_missing = await client.post(
        "/api/v1/auth/login",
        json={"email": active_user.email, "password": "Str0ngPass!"},
        headers={
            "Cookie": f"{settings.CSRF_COOKIE_NAME}={csrf_tok}",
            settings.CSRF_HEADER_NAME: csrf_tok,
        },
    )
    assert r_missing.status_code == 403
    assert "origin" in r_missing.json()["detail"].lower()

    # 2. Untrusted / suffix-spoofed / null origins -> 403
    for bad_origin in (
        "https://evil.example.com",
        "http://localhost:5173.evil.com",
        "http://evil-localhost:5173",
        "null",
        "http://localhost:5173/extra-path",
    ):
        r_bad = await client.post(
            "/api/v1/auth/login",
            json={"email": active_user.email, "password": "Str0ngPass!"},
            headers={
                "Origin": bad_origin,
                "Cookie": f"{settings.CSRF_COOKIE_NAME}={csrf_tok}",
                settings.CSRF_HEADER_NAME: csrf_tok,
            },
        )
        assert r_bad.status_code == 403, f"Expected 403 for origin {bad_origin}"

    # 3. Untrusted Origin CANNOT fall back to trusted Referer -> 403
    r_bad_origin_good_ref = await client.post(
        "/api/v1/auth/login",
        json={"email": active_user.email, "password": "Str0ngPass!"},
        headers={
            "Origin": "https://evil.example.com",
            "Referer": "http://localhost:5173/login",
            "Cookie": f"{settings.CSRF_COOKIE_NAME}={csrf_tok}",
            settings.CSRF_HEADER_NAME: csrf_tok,
        },
    )
    assert r_bad_origin_good_ref.status_code == 403

    # 4. Absent Origin with trusted Referer fallback -> allowed through to auth
    r_good_ref = await client.post(
        "/api/v1/auth/login",
        json={"email": active_user.email, "password": "Str0ngPass!"},
        headers={
            "Referer": "http://localhost:5173/login",
            "Cookie": f"{settings.CSRF_COOKIE_NAME}={csrf_tok}",
            settings.CSRF_HEADER_NAME: csrf_tok,
        },
    )
    assert r_good_ref.status_code == 200

    # 5. Untrusted Host header rejected by TrustedHostMiddleware -> 400
    r_bad_host = await client.get(
        "/api/v1/health",
        headers={"Host": "evil.example.com"},
    )
    assert r_bad_host.status_code == 400

    # 6. CORS preflight accepts trusted origin with credentials & rejects untrusted origin
    preflight_ok = await client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": TRUSTED_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": f"content-type,{settings.CSRF_HEADER_NAME.lower()}",
        },
    )
    assert preflight_ok.status_code == 200
    assert preflight_ok.headers.get("access-control-allow-origin") == TRUSTED_ORIGIN
    assert preflight_ok.headers.get("access-control-allow-credentials") == "true"

    preflight_bad = await client.options(
        "/api/v1/auth/login",
        headers={
            "Origin": "https://evil.example.com",
            "Access-Control-Request-Method": "POST",
        },
    )
    assert "access-control-allow-origin" not in preflight_bad.headers


# ---------------------------------------------------------------------------
# Regression tests for Phase 3.1.2 fixes
# ---------------------------------------------------------------------------


def test_verify_password_with_malformed_hash_returns_false():
    """Malformed hash must fail safely and return False without raising."""
    assert verify_password("AnyPassword1!", "malformed_not_argon2_hash") is False
    assert verify_password("AnyPassword1!", "$invalid$format$") is False


@pytest.mark.asyncio
async def test_login_with_malformed_stored_hash_returns_401(
    client: AsyncClient, db_session: AsyncSession
):
    """User with a corrupt password hash must receive generic 401, not 500."""
    corrupt_user = User(
        id=uuid.uuid4(),
        name="Corrupt Hash User",
        email="corrupt@example.com",
        password_hash="corrupt_hash_not_argon2",
        is_active=True,
    )
    db_session.add(corrupt_user)
    await db_session.commit()

    response = await _login_with_csrf(client, "corrupt@example.com", "Str0ngPass!")
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"


def test_dummy_verification_cannot_authenticate():
    """Dummy verification on None hash must never return True."""
    assert verify_password("TrackEdge_Internal_Dummy_Password_Not_Usable_For_Auth_2026", None) is False


def test_production_secret_key_validation():
    from pydantic import ValidationError
    from app.core.config import DEV_FALLBACK_SECRET_KEY, Settings

    # 1. Production with dev fallback must be rejected
    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None, ENVIRONMENT="production", SECRET_KEY=DEV_FALLBACK_SECRET_KEY)
    assert "SECRET_KEY must be explicitly set" in str(exc_info.value)

    # 2. Production with missing/empty secret must be rejected
    with pytest.raises(ValidationError):
        Settings(_env_file=None, ENVIRONMENT="production", SECRET_KEY="")

    # 3. Production with secret shorter than 32 characters must be rejected
    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None, ENVIRONMENT="production", SECRET_KEY="short-secret-under-32-chars")
    assert "at least 32 characters" in str(exc_info.value)

    # 4. Production with valid 32+ character secret must succeed
    valid_prod = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        SECRET_KEY="x" * 32,
        DATABASE_URL="postgresql+asyncpg://user:pass@localhost:5432/db",
    )
    assert valid_prod.ENVIRONMENT == "production"

    # 5. Development with default fallback must succeed
    dev_settings = Settings(_env_file=None, ENVIRONMENT="development")
    assert dev_settings.SECRET_KEY == DEV_FALLBACK_SECRET_KEY

    # 6. Error messages must not leak the secret key value
    with pytest.raises(ValidationError) as exc_info:
        Settings(_env_file=None, ENVIRONMENT="production", SECRET_KEY="leak-test-secret-value-1234")
    assert "leak-test-secret-value-1234" not in exc_info.value.errors()[0]["msg"]


def test_jwt_decode_missing_exp_claim_raises_401():
    from fastapi import HTTPException
    from jose import jwt

    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "tv": 1},
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    with pytest.raises(HTTPException) as exc_info:
        decode_access_token(token)
    assert exc_info.value.status_code == 401


def test_jwt_decode_missing_sub_claim_raises_401():
    from fastapi import HTTPException
    from jose import jwt

    token = jwt.encode(
        {"exp": 9999999999, "tv": 1},
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    with pytest.raises(HTTPException) as exc_info:
        decode_access_token(token)
    assert exc_info.value.status_code == 401


def test_jwt_decode_empty_sub_claim_raises_401():
    from fastapi import HTTPException
    from jose import jwt

    token = jwt.encode(
        {"sub": "   ", "exp": 9999999999, "tv": 1},
        settings.SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    with pytest.raises(HTTPException) as exc_info:
        decode_access_token(token)
    assert exc_info.value.status_code == 401


def test_jwt_decode_missing_or_invalid_tv_claim_raises_401():
    from fastapi import HTTPException
    from jose import jwt

    for payload in (
        {"sub": str(uuid.uuid4()), "exp": 9999999999},
        {"sub": str(uuid.uuid4()), "exp": 9999999999, "tv": "1"},
        {"sub": str(uuid.uuid4()), "exp": 9999999999, "tv": 0},
        {"sub": str(uuid.uuid4()), "exp": 9999999999, "tv": True},
    ):
        token = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
        with pytest.raises(HTTPException) as exc_info:
            decode_access_token(token)
        assert exc_info.value.status_code == 401


def test_jwt_decode_wrong_signing_key_raises_401():
    from fastapi import HTTPException
    from jose import jwt

    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "tv": 1, "exp": 9999999999},
        "wrong-secret-key-that-does-not-match",
        algorithm="HS256",
    )
    with pytest.raises(HTTPException) as exc_info:
        decode_access_token(token)
    assert exc_info.value.status_code == 401


def test_jwt_decode_unexpected_algorithm_raises_401():
    from fastapi import HTTPException
    from jose import jwt

    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "tv": 1, "exp": 9999999999},
        settings.SECRET_KEY,
        algorithm="HS384",
    )
    with pytest.raises(HTTPException) as exc_info:
        decode_access_token(token)
    assert exc_info.value.status_code == 401


@pytest.mark.asyncio
async def test_login_oversized_password_returns_422(client: AsyncClient, active_user: User):
    """Password longer than 128 characters must be rejected at schema validation."""
    oversized = "A" * 129
    response = await _login_with_csrf(client, active_user.email, oversized)
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_login_max_allowed_password_length_accepted(
    client: AsyncClient, active_user: User
):
    """Password of exactly 128 characters passes schema validation."""
    max_len_pass = "A" * 128
    response = await _login_with_csrf(client, active_user.email, max_len_pass)
    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid credentials"


@pytest.mark.asyncio
async def test_login_email_casing_insensitivity(
    client: AsyncClient, db_session: AsyncSession
):
    """Login must succeed regardless of submitted email casing vs stored casing."""
    cased_user = User(
        id=uuid.uuid4(),
        name="Cased User",
        email="MixedCase.User@TrackEdge.IO",
        password_hash=hash_password("CasePass123!"),
        is_active=True,
    )
    db_session.add(cased_user)
    await db_session.commit()

    cases = [
        "mixedcase.user@trackedge.io",
        "MIXEDCASE.USER@TRACKEDGE.IO",
        "MixedCase.User@TrackEdge.IO",
    ]
    for email_variant in cases:
        client.cookies.clear()
        response = await _login_with_csrf(client, email_variant, "CasePass123!")
        assert response.status_code == 200, f"Failed for email: {email_variant}"
        assert response.json()["authenticated"] is True


@pytest.mark.asyncio
async def test_user_deactivated_after_token_issued_rejected_on_me(
    client: AsyncClient, active_user: User, db_session: AsyncSession
):
    """A token issued to a user who is subsequently deactivated is rejected."""
    login_r = await _login_with_csrf(client, active_user.email, "Str0ngPass!")
    assert login_r.status_code == 200

    me_r1 = await client.get("/api/v1/auth/me")
    assert me_r1.status_code == 200

    active_user.is_active = False
    db_session.add(active_user)
    await db_session.commit()

    me_r2 = await client.get("/api/v1/auth/me")
    assert me_r2.status_code == 401
    assert me_r2.json()["detail"] == "Could not validate credentials"
