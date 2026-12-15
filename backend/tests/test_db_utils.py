"""Test database infrastructure and safety utilities for TrackEdge.

Supports:
- Default: in-memory SQLite ('sqlite+aiosqlite:///:memory:') with foreign key PRAGMA.
- Explicit: PostgreSQL test database ('postgresql+asyncpg://.../<name>_test_disposable')
  when TEST_DATABASE_URL is provided in environment.

Guards:
- Fails closed if PostgreSQL database name does not end with '_test_disposable'.
- Fails closed if production DATABASE_URL or system databases are targeted.
- Fails closed if remote PostgreSQL host is targeted without ALLOW_REMOTE_TEST_DATABASE=1.
- Fails closed if unapproved query parameters or 'options' are present in URL.
- Fails closed if active connected database (SELECT current_database()) does not match
  disposable test naming policy or expected database name.
- Sanitizes credentials in exceptions and logs.
"""
import ipaddress
import os
import urllib.parse
from typing import Optional
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncEngine
from app.core.config import settings
from app.core.database import Base

DEFAULT_SQLITE_TEST_URL = "sqlite+aiosqlite:///:memory:"
REQUIRED_POSTGRES_SUFFIX = "_test_disposable"
FORBIDDEN_DB_NAMES = {"postgres", "template1", "default", "trackedge", "root"}
ALLOWED_POSTGRES_QUERY_PARAMS = {"ssl", "sslmode"}


class UnsafeTestDatabaseError(Exception):
    """Raised when a test database URL fails safety checks or targets a non-disposable database."""
    pass


def sanitize_db_url(url: str) -> str:
    """Mask credentials in database connection string for safe error reporting."""
    if not url:
        return ""
    try:
        parsed = urllib.parse.urlsplit(url)
        if parsed.password:
            netloc = f"{parsed.username or ''}:***@{parsed.hostname or ''}"
            if parsed.port:
                netloc += f":{parsed.port}"
            return urllib.parse.urlunsplit((parsed.scheme, netloc, parsed.path, parsed.query, parsed.fragment))
        return url
    except Exception:
        return "<sanitized-db-url>"


def is_loopback_host(hostname: Optional[str]) -> bool:
    """Check if a hostname resolves strictly to a local loopback address."""
    if not hostname:
        return False
    host = hostname.strip().lower()
    if host in {"localhost", "127.0.0.1", "::1"}:
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_loopback
    except ValueError:
        return False


def validate_test_database_name(db_name: Optional[str]) -> str:
    """Validate that a database name complies with disposable test database policy."""
    if not db_name or not db_name.strip():
        raise UnsafeTestDatabaseError("PostgreSQL test database URL is missing a target database name.")

    clean_name = db_name.strip()

    # Mandatory disposable suffix check
    if not clean_name.endswith(REQUIRED_POSTGRES_SUFFIX):
        sanitized_name = urllib.parse.quote(clean_name)
        raise UnsafeTestDatabaseError(
            f"Unsafe test database name '{sanitized_name}'. "
            f"To protect live data from destructive test setup, PostgreSQL test database names "
            f"must end with '{REQUIRED_POSTGRES_SUFFIX}'."
        )

    # Guard against production/system keywords
    lower_name = clean_name.lower()
    if lower_name in FORBIDDEN_DB_NAMES:
        raise UnsafeTestDatabaseError(
            f"Test database name '{clean_name}' targets a protected system or default database."
        )
    if "prod" in lower_name or "production" in lower_name:
        raise UnsafeTestDatabaseError(
            "Test database name contains forbidden keyword 'prod' or 'production'."
        )

    return clean_name


def validate_test_database_url(url: str) -> str:
    """Validate that the test database URL is safe for test execution and schema reset."""
    if not url or not url.strip():
        raise UnsafeTestDatabaseError("Test database URL cannot be empty.")

    clean_url = url.strip()

    # 1. SQLite validation
    if clean_url.startswith("sqlite"):
        return clean_url

    # 2. Scheme validation for PostgreSQL
    if clean_url.startswith("postgresql://") or clean_url.startswith("postgres://"):
        raise UnsafeTestDatabaseError(
            "PostgreSQL test database URL must use the asyncpg driver ('postgresql+asyncpg://'). "
            "Synchronous driver schemes are not supported for async tests."
        )

    if not clean_url.startswith("postgresql+asyncpg://"):
        sanitized = sanitize_db_url(clean_url)
        raise UnsafeTestDatabaseError(
            f"Unsupported test database scheme in '{sanitized}'. "
            "Only SQLite ('sqlite+aiosqlite://') and PostgreSQL ('postgresql+asyncpg://') are supported."
        )

    # 3. Hostname parsing and remote opt-in validation (S-2)
    try:
        parsed = urllib.parse.urlsplit(clean_url)
    except Exception:
        raise UnsafeTestDatabaseError("Malformed PostgreSQL test database URL.")

    hostname = parsed.hostname
    if not is_loopback_host(hostname):
        remote_opt_in = os.environ.get("ALLOW_REMOTE_TEST_DATABASE")
        if remote_opt_in != "1":
            sanitized_host = urllib.parse.quote(hostname or "unknown")
            raise UnsafeTestDatabaseError(
                f"Connecting to non-loopback PostgreSQL test database host '{sanitized_host}' "
                "requires explicit opt-in: set environment variable ALLOW_REMOTE_TEST_DATABASE=1."
            )

    # 4. Query parameter validation (S-3)
    if parsed.query:
        query_params = urllib.parse.parse_qs(parsed.query, keep_blank_values=True)
        for param in query_params:
            param_lower = param.strip().lower()
            if param_lower == "options":
                raise UnsafeTestDatabaseError(
                    "PostgreSQL test database URL cannot contain 'options' query parameter."
                )
            if param_lower not in ALLOWED_POSTGRES_QUERY_PARAMS:
                sanitized_param = urllib.parse.quote(param)
                allowed_str = ", ".join(sorted(ALLOWED_POSTGRES_QUERY_PARAMS))
                raise UnsafeTestDatabaseError(
                    f"Unapproved query parameter '{sanitized_param}' in PostgreSQL test database URL. "
                    f"Only approved connection parameters ({allowed_str}) are permitted."
                )

    # 5. Database name extraction and validation
    path = parsed.path.lstrip("/")
    db_name = path.split("?")[0].strip()
    validate_test_database_name(db_name)

    # 6. Guard against matching application production DATABASE_URL
    app_db_url = getattr(settings, "DATABASE_URL", "")
    if app_db_url and clean_url == app_db_url and not clean_url.startswith("sqlite"):
        raise UnsafeTestDatabaseError(
            "TEST_DATABASE_URL matches the application's configured DATABASE_URL. "
            "Tests must run against a distinct disposable test database."
        )

    return clean_url


def get_test_database_url() -> str:
    """Retrieve and validate the test database URL.

    - Returns TEST_DATABASE_URL if explicitly provided in environment.
    - Otherwise defaults to isolated in-memory SQLite ('sqlite+aiosqlite:///:memory:').
    - Never falls back to application's production DATABASE_URL.
    """
    raw_env_url = os.environ.get("TEST_DATABASE_URL")
    if raw_env_url is not None and raw_env_url.strip():
        return validate_test_database_url(raw_env_url.strip())
    return DEFAULT_SQLITE_TEST_URL


def create_test_engine(test_url: Optional[str] = None) -> AsyncEngine:
    """Create a configured AsyncEngine for test execution.

    - Applies SQLite foreign key PRAGMA listener only to SQLite connections.
    - Leaves PostgreSQL engine free of SQLite-specific hooks.
    """
    url = test_url if test_url is not None else get_test_database_url()
    validated_url = validate_test_database_url(url)

    engine = create_async_engine(validated_url, echo=False)

    if validated_url.startswith("sqlite"):
        @event.listens_for(engine.sync_engine, "connect")
        def set_sqlite_pragma(dbapi_connection, connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


async def _verify_connected_database(conn, engine_url: str) -> None:
    """Query live server to confirm connected database name matches disposable test policy (S-1)."""
    if str(engine_url).startswith("sqlite"):
        return
    result = await conn.execute(text("SELECT current_database()"))
    current_db = result.scalar()
    validate_test_database_name(current_db)

    parsed = urllib.parse.urlsplit(str(engine_url))
    expected_db = parsed.path.lstrip("/").split("?")[0].strip()
    if current_db != expected_db:
        raise UnsafeTestDatabaseError(
            f"Connected database '{current_db}' does not match expected test database '{expected_db}'."
        )


async def setup_test_database(engine: AsyncEngine) -> None:
    """Validate database safety and create all tables for test execution."""
    validate_test_database_url(str(engine.url))
    async with engine.begin() as conn:
        await _verify_connected_database(conn, str(engine.url))
        await conn.run_sync(Base.metadata.create_all)


async def teardown_test_database(engine: AsyncEngine) -> None:
    """Validate database safety and drop all test tables after test execution."""
    validate_test_database_url(str(engine.url))
    async with engine.begin() as conn:
        await _verify_connected_database(conn, str(engine.url))
        await conn.run_sync(Base.metadata.drop_all)
