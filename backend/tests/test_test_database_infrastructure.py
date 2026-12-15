"""Unit tests for test database selection, validation, and destructive operation safeguards."""
import os
import pytest
from unittest.mock import patch, MagicMock
from sqlalchemy import inspect
from tests.test_db_utils import (
    DEFAULT_SQLITE_TEST_URL,
    REQUIRED_POSTGRES_SUFFIX,
    UnsafeTestDatabaseError,
    get_test_database_url,
    validate_test_database_url,
    sanitize_db_url,
    create_test_engine,
    setup_test_database,
    teardown_test_database,
)


def test_sqlite_remains_default_when_env_absent(monkeypatch):
    """When TEST_DATABASE_URL is not set, default to isolated in-memory SQLite."""
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    assert get_test_database_url() == DEFAULT_SQLITE_TEST_URL

    monkeypatch.setenv("TEST_DATABASE_URL", "   ")
    assert get_test_database_url() == DEFAULT_SQLITE_TEST_URL


def test_valid_explicit_postgresql_test_url_selected(monkeypatch):
    """When a valid PostgreSQL test URL ending with '_test_disposable' is provided, it is selected."""
    valid_pg = "postgresql+asyncpg://test_u:test_p@localhost:5432/trackedge_local_test_disposable"
    monkeypatch.setenv("TEST_DATABASE_URL", valid_pg)
    assert get_test_database_url() == valid_pg


def test_non_test_postgresql_database_name_rejected_before_destructive_setup():
    """Databases that do not end with '_test_disposable' or contain forbidden names are rejected."""
    # 1. Missing required disposable suffix
    with pytest.raises(UnsafeTestDatabaseError) as exc_suffix:
        validate_test_database_url("postgresql+asyncpg://u:p@localhost:5432/trackedge")
    assert "must end with '_test_disposable'" in str(exc_suffix.value)

    # 2. System database names
    with pytest.raises(UnsafeTestDatabaseError) as exc_sys:
        validate_test_database_url("postgresql+asyncpg://u:p@localhost:5432/postgres")
    assert "must end with '_test_disposable'" in str(exc_sys.value)

    # 3. Production keywords
    with pytest.raises(UnsafeTestDatabaseError) as exc_prod:
        validate_test_database_url("postgresql+asyncpg://u:p@localhost:5432/production_app_test_disposable")
    assert "forbidden keyword 'prod' or 'production'" in str(exc_prod.value)

    # 4. Missing database name
    with pytest.raises(UnsafeTestDatabaseError) as exc_missing:
        validate_test_database_url("postgresql+asyncpg://u:p@localhost:5432/")
    assert "missing a target database name" in str(exc_missing.value)


def test_production_database_url_never_silently_selected(monkeypatch):
    """Production DATABASE_URL is never used as test database without explicit test validation."""
    monkeypatch.delenv("TEST_DATABASE_URL", raising=False)
    with patch("tests.test_db_utils.settings") as mock_settings:
        mock_settings.DATABASE_URL = "postgresql+asyncpg://prod_user:prod_pass@prod_host:5432/trackedge_prod"
        # Even with production DATABASE_URL in settings, default test URL remains SQLite
        assert get_test_database_url() == DEFAULT_SQLITE_TEST_URL

        # If TEST_DATABASE_URL explicitly points to production DATABASE_URL, it fails closed
        monkeypatch.setenv("TEST_DATABASE_URL", mock_settings.DATABASE_URL)
        with pytest.raises(UnsafeTestDatabaseError):
            get_test_database_url()


def test_invalid_test_configuration_fails_safely():
    """Invalid database schemes fail closed without exposing credentials."""
    secret_pass = "super_secret_password_12345"

    # Missing asyncpg driver scheme
    sync_url = f"postgresql://user:{secret_pass}@localhost:5432/db_test_disposable"
    with pytest.raises(UnsafeTestDatabaseError) as exc_sync:
        validate_test_database_url(sync_url)
    assert "postgresql+asyncpg://" in str(exc_sync.value)
    assert secret_pass not in str(exc_sync.value)

    # Unsupported database type
    mysql_url = f"mysql+asyncmy://user:{secret_pass}@localhost:5432/db_test_disposable"
    with pytest.raises(UnsafeTestDatabaseError) as exc_mysql:
        validate_test_database_url(mysql_url)
    assert "Unsupported test database scheme" in str(exc_mysql.value)
    assert secret_pass not in str(exc_mysql.value)

    # Sanitizer masks password
    sanitized = sanitize_db_url(sync_url)
    assert secret_pass not in sanitized
    assert "***" in sanitized


def test_sqlite_hooks_not_applied_to_postgresql():
    """SQLite PRAGMA listeners are registered for SQLite engines but NOT for PostgreSQL engines."""
    # 1. SQLite engine registers connect listener
    with patch("tests.test_db_utils.event.listens_for") as mock_listens_for, \
         patch("tests.test_db_utils.create_async_engine") as mock_create_engine:
        mock_engine = MagicMock()
        mock_create_engine.return_value = mock_engine

        sqlite_engine = create_test_engine(DEFAULT_SQLITE_TEST_URL)
        mock_create_engine.assert_called_once_with(DEFAULT_SQLITE_TEST_URL, echo=False)
        mock_listens_for.assert_called_once_with(mock_engine.sync_engine, "connect")

    # 2. PostgreSQL engine does not register SQLite connect listener
    pg_url = "postgresql+asyncpg://u:p@localhost:5432/unit_test_disposable"
    with patch("tests.test_db_utils.event.listens_for") as mock_listens_for, \
         patch("tests.test_db_utils.create_async_engine") as mock_create_engine:
        mock_engine = MagicMock()
        mock_create_engine.return_value = mock_engine

        pg_engine = create_test_engine(pg_url)
        mock_create_engine.assert_called_once_with(pg_url, echo=False)
        mock_listens_for.assert_not_called()


@pytest.mark.asyncio
async def test_destructive_operations_fail_closed_on_unsafe_engine():
    """setup_test_database and teardown_test_database reject non-disposable database engines."""
    unsafe_engine = MagicMock()
    unsafe_engine.url = "postgresql+asyncpg://u:p@localhost:5432/live_customer_db"

    with pytest.raises(UnsafeTestDatabaseError):
        await setup_test_database(unsafe_engine)

    with pytest.raises(UnsafeTestDatabaseError):
        await teardown_test_database(unsafe_engine)


def test_loopback_postgresql_hosts_work_without_remote_opt_in(monkeypatch):
    """Loopback hosts (localhost, 127.0.0.1, ::1) are permitted without ALLOW_REMOTE_TEST_DATABASE."""
    monkeypatch.delenv("ALLOW_REMOTE_TEST_DATABASE", raising=False)

    for host in ["localhost", "127.0.0.1", "[::1]"]:
        url = f"postgresql+asyncpg://u:p@{host}:5432/my_test_disposable"
        assert validate_test_database_url(url) == url


def test_remote_postgresql_hosts_fail_without_explicit_opt_in(monkeypatch):
    """Non-loopback PostgreSQL hosts fail closed when ALLOW_REMOTE_TEST_DATABASE is absent."""
    monkeypatch.delenv("ALLOW_REMOTE_TEST_DATABASE", raising=False)

    for host in ["db.example.com", "192.168.1.50", "localhost.attacker.com", "evil-localhost"]:
        url = f"postgresql+asyncpg://u:p@{host}:5432/my_test_disposable"
        with pytest.raises(UnsafeTestDatabaseError) as exc_info:
            validate_test_database_url(url)
        assert "ALLOW_REMOTE_TEST_DATABASE=1" in str(exc_info.value)


def test_remote_postgresql_hosts_work_when_opt_in_is_exactly_one(monkeypatch):
    """Non-loopback PostgreSQL hosts succeed when ALLOW_REMOTE_TEST_DATABASE is exactly '1'."""
    monkeypatch.setenv("ALLOW_REMOTE_TEST_DATABASE", "1")
    remote_url = "postgresql+asyncpg://u:p@db.remote-test-host.internal:5432/my_test_disposable"
    assert validate_test_database_url(remote_url) == remote_url


def test_remote_postgresql_hosts_invalid_opt_in_values_fail_closed(monkeypatch):
    """Opt-in values other than exact string '1' fail closed."""
    remote_url = "postgresql+asyncpg://u:p@db.remote-test-host.internal:5432/my_test_disposable"

    for invalid_opt in ["true", "TRUE", "yes", "2", "0", "", " 1 ", "enabled"]:
        monkeypatch.setenv("ALLOW_REMOTE_TEST_DATABASE", invalid_opt)
        with pytest.raises(UnsafeTestDatabaseError) as exc_info:
            validate_test_database_url(remote_url)
        assert "ALLOW_REMOTE_TEST_DATABASE=1" in str(exc_info.value)


def test_postgresql_options_parameter_rejected():
    """PostgreSQL 'options' query parameter is strictly rejected."""
    url = "postgresql+asyncpg://u:p@localhost:5432/my_test_disposable?options=-csearch_path%3Dprod"
    with pytest.raises(UnsafeTestDatabaseError) as exc_info:
        validate_test_database_url(url)
    assert "cannot contain 'options' query parameter" in str(exc_info.value)


def test_unapproved_query_parameters_rejected():
    """Only approved connection parameters (ssl, sslmode) are permitted in PostgreSQL test URLs."""
    # Approved parameter passes
    approved_url = "postgresql+asyncpg://u:p@localhost:5432/my_test_disposable?ssl=require"
    assert validate_test_database_url(approved_url) == approved_url

    # Unapproved parameters fail closed
    for unapproved in [
        "postgresql+asyncpg://u:p@localhost:5432/my_test_disposable?search_path=prod",
        "postgresql+asyncpg://u:p@localhost:5432/my_test_disposable?application_name=test",
        "postgresql+asyncpg://u:p@localhost:5432/my_test_disposable?statement_timeout=1000",
    ]:
        with pytest.raises(UnsafeTestDatabaseError) as exc_info:
            validate_test_database_url(unapproved)
        assert "Unapproved query parameter" in str(exc_info.value)


class MockConnectionForDatabaseVerification:
    def __init__(self, current_db: str):
        self._current_db = current_db
        self.executed_queries = []
        self.executed_ddl = []

    async def execute(self, stmt):
        self.executed_queries.append(str(stmt))
        mock_res = MagicMock()
        mock_res.scalar.return_value = self._current_db
        return mock_res

    async def run_sync(self, fn):
        self.executed_ddl.append(fn)


class MockEngineForDatabaseVerification:
    def __init__(self, url: str, current_db: str):
        self.url = url
        self.conn = MockConnectionForDatabaseVerification(current_db)

    def begin(self):
        conn = self.conn

        class BeginContext:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, exc_type, exc_val, exc_tb):
                pass

        return BeginContext()


@pytest.mark.asyncio
async def test_unexpected_connected_database_rejected_before_ddl():
    """If connected database name does not match expected disposable test database, DDL is prevented."""
    # Connected database is production_db despite URL specifying test_disposable
    mock_engine = MockEngineForDatabaseVerification(
        url="postgresql+asyncpg://u:p@localhost:5432/my_test_disposable",
        current_db="production_db",
    )

    with pytest.raises(UnsafeTestDatabaseError) as exc_setup:
        await setup_test_database(mock_engine)
    assert "production" in str(exc_setup.value)
    # Zero DDL was executed
    assert len(mock_engine.conn.executed_ddl) == 0

    with pytest.raises(UnsafeTestDatabaseError) as exc_teardown:
        await teardown_test_database(mock_engine)
    assert "production" in str(exc_teardown.value)
    assert len(mock_engine.conn.executed_ddl) == 0


@pytest.mark.asyncio
async def test_actual_database_name_checked_during_setup_and_teardown():
    """SELECT current_database() is queried on actual connection during both setup and teardown."""
    mock_engine = MockEngineForDatabaseVerification(
        url="postgresql+asyncpg://u:p@localhost:5432/my_test_disposable",
        current_db="my_test_disposable",
    )

    # Setup queries current_database() and runs create_all
    await setup_test_database(mock_engine)
    assert any("current_database()" in q for q in mock_engine.conn.executed_queries)
    assert len(mock_engine.conn.executed_ddl) == 1

    # Teardown queries current_database() and runs drop_all
    mock_engine.conn.executed_queries.clear()
    mock_engine.conn.executed_ddl.clear()
    await teardown_test_database(mock_engine)
    assert any("current_database()" in q for q in mock_engine.conn.executed_queries)
    assert len(mock_engine.conn.executed_ddl) == 1

