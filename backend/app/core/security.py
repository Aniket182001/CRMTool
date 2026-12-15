"""Password hashing, JWT token, and signed CSRF utilities for TrackEdge authentication."""
import hashlib
import hmac
import logging
import secrets
import urllib.parse
from datetime import datetime, timedelta, timezone
from typing import Optional, Set, Tuple

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import HTTPException, status
from jose import JWTError, jwt

from app.core.config import normalize_origin, settings

logger = logging.getLogger(__name__)

# Argon2id hasher with OWASP-recommended parameters
_ph = PasswordHasher()

# Precomputed dummy hash for timing mitigation when user or password_hash is missing/malformed.
# Generated once at module load using the same Argon2id hasher configuration.
# Never represents a real user account and cannot authenticate a user.
_DUMMY_HASH = _ph.hash("TrackEdge_Internal_Dummy_Password_Not_Usable_For_Auth_2026")


def hash_password(plaintext: str) -> str:
    """Hash a plaintext password using Argon2id.

    Raises ValueError if the password does not meet length requirements.
    """
    if not plaintext or len(plaintext) < 8:
        raise ValueError("Password must be at least 8 characters.")
    if len(plaintext) > 128:
        raise ValueError("Password must be at most 128 characters.")
    return _ph.hash(plaintext)


def verify_password(plaintext: str, stored_hash: Optional[str]) -> bool:
    """Verify a plaintext password against a stored Argon2id hash.

    Returns False (never raises) when the hash is None, malformed, or
    when the password does not match. Never logs plaintext or hash.
    Performs dummy verification when stored_hash is missing or malformed to
    mitigate timing-based user enumeration.
    """
    if not stored_hash:
        try:
            _ph.verify(_DUMMY_HASH, plaintext)
        except Exception:
            pass
        return False

    try:
        return _ph.verify(stored_hash, plaintext)
    except VerifyMismatchError:
        return False
    except (VerificationError, InvalidHashError) as exc:
        logger.warning(
            "Password verification failed with invalid/corrupt hash: %s",
            type(exc).__name__,
        )
        try:
            _ph.verify(_DUMMY_HASH, plaintext)
        except Exception:
            pass
        return False


def create_access_token(
    subject: str,
    token_version: int = 1,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """Create a signed JWT access token including the user's token_version ('tv').

    Args:
        subject: The unique identifier to encode as the ``sub`` claim
                 (typically a stringified user UUID).
        token_version: Current user token_version integer for logout revocation.
        expires_delta: Optional custom expiry; defaults to
                       ``settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES``.
    """
    if not subject or not str(subject).strip():
        raise ValueError("Token subject ('sub') must not be empty.")
    if not isinstance(token_version, int) or isinstance(token_version, bool) or token_version < 1:
        raise ValueError("Token version ('tv') must be a positive integer.")
    if expires_delta is None:
        expires_delta = timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES)
    expire = datetime.now(timezone.utc) + expires_delta
    payload = {"sub": str(subject), "tv": token_version, "exp": expire}
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> Tuple[str, int]:
    """Decode a JWT access token and return ``(sub, token_version)``.

    Raises HTTPException 401 on any failure (expired, invalid signature,
    missing ``sub``, ``tv``, or ``exp`` claims, unexpected algorithm, etc.).
    The algorithm is always read from server-side settings — never from the
    token header.
    """
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
    )
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"verify_exp": True, "require_exp": True, "require_sub": True},
        )
        sub: Optional[str] = payload.get("sub")
        tv = payload.get("tv")
        if not sub or not isinstance(sub, str) or not sub.strip():
            raise credentials_exception
        if not isinstance(tv, int) or isinstance(tv, bool) or tv < 1:
            raise credentials_exception
        return sub, tv
    except JWTError:
        raise credentials_exception


# ---------------------------------------------------------------------------
# Signed Double-Submit CSRF & Explicit Origin Validation
# ---------------------------------------------------------------------------

_CSRF_KEY_CONTEXT = b"trackedge-csrf-signing-key-v1"


def _derive_csrf_signing_key() -> bytes:
    """Derive a purpose-specific HMAC signing key from SECRET_KEY."""
    return hmac.new(
        settings.SECRET_KEY.encode("utf-8"),
        _CSRF_KEY_CONTEXT,
        hashlib.sha256,
    ).digest()


def generate_csrf_token() -> str:
    """Generate a cryptographically random nonce paired with an HMAC-SHA256 signature."""
    nonce = secrets.token_urlsafe(32)
    signature = hmac.new(
        _derive_csrf_signing_key(),
        nonce.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"{nonce}.{signature}"


def verify_csrf_tokens(cookie_token: Optional[str], header_token: Optional[str]) -> bool:
    """Verify signed double-submit CSRF tokens using constant-time comparison."""
    if not cookie_token or not header_token:
        return False
    if not isinstance(cookie_token, str) or not isinstance(header_token, str):
        return False
    if not hmac.compare_digest(cookie_token, header_token):
        return False

    parts = cookie_token.split(".")
    if len(parts) != 2:
        return False
    nonce, provided_sig = parts
    if not nonce or len(nonce) < 16 or not provided_sig:
        return False

    expected_sig = hmac.new(
        _derive_csrf_signing_key(),
        nonce.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(provided_sig, expected_sig)


def extract_origin_from_referer(referer: Optional[str]) -> Optional[str]:
    """Extract normalized origin from a Referer URL, or None if invalid/missing."""
    if not referer or not isinstance(referer, str):
        return None
    cleaned = referer.strip()
    if not cleaned:
        return None
    try:
        parsed = urllib.parse.urlsplit(cleaned)
    except Exception:
        return None
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    hostname = (parsed.hostname or "").lower()
    if not hostname:
        return None
    try:
        port = parsed.port
    except ValueError:
        return None

    host_part = f"[{hostname}]" if ":" in hostname else hostname
    if port is not None and not (
        (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
    ):
        return f"{scheme}://{host_part}:{port}"
    return f"{scheme}://{host_part}"


def validate_request_origin(
    origin_header: Optional[str],
    referer_header: Optional[str],
    trusted_origins: Set[str],
) -> bool:
    """Validate request Origin (or Referer fallback when Origin is absent) by exact match."""
    if origin_header is not None:
        try:
            normalized = normalize_origin(origin_header)
        except ValueError:
            return False
        return normalized in trusted_origins

    if referer_header is not None:
        extracted = extract_origin_from_referer(referer_header)
        if not extracted:
            return False
        return extracted in trusted_origins

    return False
