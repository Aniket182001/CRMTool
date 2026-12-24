"""Unit tests for configuration validation across development and production environments."""
import pytest
from pydantic import ValidationError
from app.core.config import Settings, DEV_FALLBACK_SECRET_KEY, MIN_SECRET_KEY_LENGTH

VALID_PROD_SECRET = "a" * MIN_SECRET_KEY_LENGTH
VALID_PG_URL = "postgresql+asyncpg://prod_user:prod_pass@db.example.com:5432/trackedge"
VALID_PROD_CORS = ["https://crm.example.com"]


def test_production_valid_configuration():
    """Production succeeds when all security requirements are satisfied."""
    settings = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        SECRET_KEY=VALID_PROD_SECRET,
        DATABASE_URL=VALID_PG_URL,
        CORS_ORIGINS=VALID_PROD_CORS,
        DEBUG=False,
    )
    assert settings.ENVIRONMENT == "production"
    assert settings.DEBUG is False
    assert settings.DATABASE_URL == VALID_PG_URL
    assert settings.CORS_ORIGINS == VALID_PROD_CORS


def test_production_sqlite_default_rejected():
    """Production rejects SQLite databases."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY=VALID_PROD_SECRET,
            DATABASE_URL="sqlite+aiosqlite:///./test.db",
            CORS_ORIGINS=VALID_PROD_CORS,
            DEBUG=False,
        )
    assert "SQLite is not permitted" in str(exc_info.value)


def test_production_invalid_or_missing_database_url_rejected():
    """Production rejects missing or non-postgresql+asyncpg database URLs."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY=VALID_PROD_SECRET,
            DATABASE_URL="mysql+aiomysql://user:pass@localhost/db",
            CORS_ORIGINS=VALID_PROD_CORS,
            DEBUG=False,
        )
    assert "postgresql+asyncpg://" in str(exc_info.value)

    with pytest.raises(ValidationError) as exc_info_empty:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY=VALID_PROD_SECRET,
            DATABASE_URL="",
            CORS_ORIGINS=VALID_PROD_CORS,
            DEBUG=False,
        )
    assert "DATABASE_URL must be explicitly configured" in str(exc_info_empty.value)


def test_production_debug_enabled_rejected():
    """Production rejects DEBUG=True."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY=VALID_PROD_SECRET,
            DATABASE_URL=VALID_PG_URL,
            CORS_ORIGINS=VALID_PROD_CORS,
            DEBUG=True,
        )
    assert "DEBUG mode must be disabled" in str(exc_info.value)


def test_production_wildcard_cors_rejected():
    """Production rejects wildcard '*' CORS origins in list or string form."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY=VALID_PROD_SECRET,
            DATABASE_URL=VALID_PG_URL,
            CORS_ORIGINS=["*"],
            DEBUG=False,
        )
    assert "Wildcard '*' CORS origins are not permitted" in str(exc_info.value)

    with pytest.raises(ValidationError) as exc_info_str:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY=VALID_PROD_SECRET,
            DATABASE_URL=VALID_PG_URL,
            CORS_ORIGINS="*",
            DEBUG=False,
        )
    assert "Wildcard '*' CORS origins are not permitted" in str(exc_info_str.value)


def test_production_empty_cors_rejected():
    """Production rejects empty CORS origins."""
    with pytest.raises(ValidationError) as exc_info:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY=VALID_PROD_SECRET,
            DATABASE_URL=VALID_PG_URL,
            CORS_ORIGINS="",
            DEBUG=False,
        )
    assert "Explicit allowed CORS origins must be configured" in str(exc_info.value)


def test_production_default_or_short_secret_key_rejected():
    """Production rejects default fallback or weak secret keys."""
    with pytest.raises(ValidationError) as exc_info_default:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY=DEV_FALLBACK_SECRET_KEY,
            DATABASE_URL=VALID_PG_URL,
            CORS_ORIGINS=VALID_PROD_CORS,
            DEBUG=False,
        )
    assert "SECRET_KEY must be explicitly set" in str(exc_info_default.value)

    with pytest.raises(ValidationError) as exc_info_short:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY="short-secret-key",
            DATABASE_URL=VALID_PG_URL,
            CORS_ORIGINS=VALID_PROD_CORS,
            DEBUG=False,
        )
    assert "at least 32 characters" in str(exc_info_short.value)


def test_development_using_sqlite_allowed():
    """Development environment permits SQLite database and fallback secret key."""
    settings = Settings(
        _env_file=None,
        ENVIRONMENT="development",
        DATABASE_URL="sqlite+aiosqlite:///./test.db",
        DEBUG=False,
    )
    assert settings.ENVIRONMENT == "development"
    assert settings.DATABASE_URL.startswith("sqlite")
    assert settings.DEBUG is False


def test_development_debug_enabled_allowed():
    """Development environment permits DEBUG=True."""
    settings = Settings(
        _env_file=None,
        ENVIRONMENT="development",
        DEBUG=True,
    )
    assert settings.ENVIRONMENT == "development"
    assert settings.DEBUG is True


def test_production_cookie_and_trusted_host_validation():
    """Production enforces Secure cookies and explicit non-wildcard TrustedHosts."""
    with pytest.raises(ValidationError) as exc_cookie:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY=VALID_PROD_SECRET,
            DATABASE_URL=VALID_PG_URL,
            CORS_ORIGINS=VALID_PROD_CORS,
            COOKIE_SECURE=False,
        )
    assert "COOKIE_SECURE" in str(exc_cookie.value)

    with pytest.raises(ValidationError) as exc_samesite:
        Settings(
            _env_file=None,
            ENVIRONMENT="development",
            COOKIE_SAMESITE="none",
            COOKIE_SECURE=False,
        )
    assert "COOKIE_SAMESITE='none'" in str(exc_samesite.value)

    with pytest.raises(ValidationError) as exc_host_wildcard:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY=VALID_PROD_SECRET,
            DATABASE_URL=VALID_PG_URL,
            CORS_ORIGINS=VALID_PROD_CORS,
            TRUSTED_HOSTS=["*"],
        )
    assert "TRUSTED_HOSTS" in str(exc_host_wildcard.value)

    with pytest.raises(ValidationError) as exc_host_test:
        Settings(
            _env_file=None,
            ENVIRONMENT="production",
            SECRET_KEY=VALID_PROD_SECRET,
            DATABASE_URL=VALID_PG_URL,
            CORS_ORIGINS=VALID_PROD_CORS,
            TRUSTED_HOSTS=["test"],
        )
    assert "Test hostnames" in str(exc_host_test.value)


def test_normalize_origin_strict_validation():
    """Origin normalizer rejects paths, wildcards, null, and credentials."""
    from app.core.config import normalize_origin

    assert normalize_origin("https://CRM.Example.com:443") == "https://crm.example.com"
    assert normalize_origin("http://localhost:5173") == "http://localhost:5173"

    for bad in ("*", "null", "https://crm.example.com/", "https://crm.example.com/path", "https://u:p@crm.example.com", "ftp://crm.example.com"):
        with pytest.raises(ValueError):
            normalize_origin(bad)


def test_create_application_disables_docs_in_production(monkeypatch):
    """Swagger/ReDoc/OpenAPI endpoints are disabled when ENVIRONMENT=production."""
    from app.core import config as config_mod
    from app.main import create_application

    prod_settings = Settings(
        _env_file=None,
        ENVIRONMENT="production",
        SECRET_KEY=VALID_PROD_SECRET,
        DATABASE_URL=VALID_PG_URL,
        CORS_ORIGINS=VALID_PROD_CORS,
        TRUSTED_HOSTS=["crm.opexaigen.com"],
        DEBUG=False,
    )
    monkeypatch.setattr(config_mod, "settings", prod_settings)
    import app.main as main_mod
    monkeypatch.setattr(main_mod, "settings", prod_settings)

    prod_app = create_application()
    assert prod_app.docs_url is None
    assert prod_app.redoc_url is None
    assert prod_app.openapi_url is None


def test_default_session_expiry_is_eight_hours(monkeypatch):
    """Default login session duration is 480 minutes (8 hours)."""
    monkeypatch.delenv("JWT_ACCESS_TOKEN_EXPIRE_MINUTES", raising=False)
    default_settings = Settings(_env_file=None)
    assert default_settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES == 480

