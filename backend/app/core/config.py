from pydantic_settings import BaseSettings, SettingsConfigDict
from typing import List, Literal, Optional, Set, Union
from pydantic import field_validator, model_validator
import urllib.parse

DEV_FALLBACK_SECRET_KEY: str = "temporary-dev-secret-key-replace-in-production"
MIN_SECRET_KEY_LENGTH: int = 32


def normalize_origin(origin: str) -> str:
    """Strictly normalize and validate an explicit HTTP(S) origin string.

    Rejects wildcards, 'null', credentials, paths, query strings, and fragments.
    """
    if not origin or not isinstance(origin, str):
        raise ValueError("Origin must be a non-empty string.")
    cleaned = origin.strip()
    if not cleaned or cleaned == "*" or cleaned.lower() == "null":
        raise ValueError("Wildcard '*' or null origins are not permitted.")
    parsed = urllib.parse.urlsplit(cleaned)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"Unsupported origin scheme in '{cleaned}'; expected http or https.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("Origins must not contain userinfo credentials.")
    if parsed.path != "" or parsed.query != "" or parsed.fragment != "":
        raise ValueError(f"Origin '{cleaned}' must not include a path, query, or fragment.")
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        raise ValueError(f"Origin '{cleaned}' must contain a valid hostname.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError(f"Origin '{cleaned}' contains an invalid port.") from exc

    host_part = f"[{hostname}]" if ":" in hostname else hostname
    if port is not None and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    ):
        return f"{scheme}://{host_part}:{port}"
    return f"{scheme}://{host_part}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore"
    )

    APP_NAME: str = "TrackEdge"
    ENVIRONMENT: str = "development"
    DEBUG: bool = False
    API_V1_STR: str = "/api/v1"
    # SECRET_KEY is also used as the JWT signing key and root key for HMAC CSRF derivation.
    SECRET_KEY: str = DEV_FALLBACK_SECRET_KEY

    # JWT configuration
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    # Strict HttpOnly Cookie + Signed Double-Submit CSRF configuration
    AUTH_COOKIE_NAME: str = "trackedge_auth_token"
    CSRF_COOKIE_NAME: str = "trackedge_csrf_token"
    CSRF_HEADER_NAME: str = "X-CSRF-Token"
    AUTH_COOKIE_PATH: str = "/api/v1"
    CSRF_COOKIE_PATH: str = "/"
    COOKIE_SAMESITE: Literal["lax", "strict", "none"] = "lax"
    COOKIE_SECURE: Optional[bool] = None
    COOKIE_DOMAIN: Optional[str] = None

    # Database configuration
    DATABASE_URL: str = "sqlite+aiosqlite:///./test.db"

    # Explicit trusted CORS / Origin list & TrustedHost list
    CORS_ORIGINS: Union[List[str], str] = ["http://localhost:5173", "http://127.0.0.1:5173"]
    TRUSTED_HOSTS: Union[List[str], str] = ["localhost", "127.0.0.1"]

    @field_validator("CORS_ORIGINS", "TRUSTED_HOSTS", mode="before")
    @classmethod
    def assemble_string_list(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip() for i in v.split(",") if i.strip()]
        elif isinstance(v, (list, str)):
            return v
        raise ValueError(v)

    @property
    def is_production(self) -> bool:
        """Return True when running in a production environment."""
        return self.ENVIRONMENT.lower().strip() in ("production", "prod")

    @property
    def effective_cookie_secure(self) -> bool:
        """Use Secure cookies by default in production unless explicitly overridden."""
        if self.COOKIE_SECURE is not None:
            return bool(self.COOKIE_SECURE)
        return self.is_production

    @property
    def trusted_origins_set(self) -> Set[str]:
        """Normalized set of explicitly trusted frontend origins for exact comparison."""
        origins = self.CORS_ORIGINS if isinstance(self.CORS_ORIGINS, list) else [self.CORS_ORIGINS]
        normalized: Set[str] = set()
        for origin in origins:
            if isinstance(origin, str) and origin.strip() and origin.strip() != "*":
                normalized.add(normalize_origin(origin))
        return normalized

    @model_validator(mode="after")
    def validate_production_configuration(self) -> "Settings":
        if self.is_production:
            # 1. SECRET_KEY validation
            if not self.SECRET_KEY or self.SECRET_KEY == DEV_FALLBACK_SECRET_KEY:
                raise ValueError(
                    "SECRET_KEY must be explicitly set to a custom value in production environments."
                )
            if len(self.SECRET_KEY) < MIN_SECRET_KEY_LENGTH:
                raise ValueError(
                    f"SECRET_KEY must be at least {MIN_SECRET_KEY_LENGTH} characters in production environments."
                )

            # 2. DEBUG validation
            if self.DEBUG:
                raise ValueError(
                    "DEBUG mode must be disabled (False) in production environments."
                )

            # 3. DATABASE_URL validation
            db_url = self.DATABASE_URL.strip() if self.DATABASE_URL else ""
            if not db_url or db_url.startswith("sqlite"):
                raise ValueError(
                    "DATABASE_URL must be explicitly configured with a PostgreSQL async connection "
                    "string in production environments; SQLite is not permitted."
                )
            if not db_url.startswith("postgresql+asyncpg://"):
                raise ValueError(
                    "DATABASE_URL must use the 'postgresql+asyncpg://' driver scheme in production environments."
                )

            # 4. CORS_ORIGINS / trusted Origin validation
            cors_list = self.CORS_ORIGINS if isinstance(self.CORS_ORIGINS, list) else [self.CORS_ORIGINS]
            if not cors_list:
                raise ValueError(
                    "Explicit allowed CORS origins must be configured in production environments."
                )
            if any(origin.strip() == "*" for origin in cors_list):
                raise ValueError(
                    "Wildcard '*' CORS origins are not permitted in production environments."
                )
            for origin in cors_list:
                normalize_origin(origin)

            # 5. TRUSTED_HOSTS validation
            hosts_list = self.TRUSTED_HOSTS if isinstance(self.TRUSTED_HOSTS, list) else [self.TRUSTED_HOSTS]
            if not hosts_list:
                raise ValueError(
                    "Explicit TRUSTED_HOSTS must be configured in production environments."
                )
            if any(h.strip() == "*" for h in hosts_list):
                raise ValueError(
                    "Wildcard '*' TRUSTED_HOSTS entries are not permitted in production environments."
                )
            if any(h.strip().lower() in ("test", "testserver") for h in hosts_list):
                raise ValueError(
                    "Test hostnames are not permitted in TRUSTED_HOSTS in production environments."
                )

            # 6. Cookie security validation
            if self.COOKIE_SECURE is False:
                raise ValueError(
                    "COOKIE_SECURE cannot be disabled (False) in production environments."
                )

        if self.COOKIE_SAMESITE == "none" and not self.effective_cookie_secure:
            raise ValueError(
                "COOKIE_SAMESITE='none' requires Secure cookies (COOKIE_SECURE=True)."
            )

        return self


settings = Settings()
