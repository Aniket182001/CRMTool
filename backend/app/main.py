"""FastAPI application entry point."""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.types import ASGIApp, Receive, Scope, Send

from app.api.v1 import api_router
from app.core.config import settings
from app.core.security import validate_request_origin, verify_csrf_tokens

_UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class OriginAndCSRFMiddleware:
    """Independent Origin validation and signed double-submit CSRF protection.

    Runs on all state-changing HTTP methods (POST, PUT, PATCH, DELETE):
    1. Exact Origin validation (or carefully parsed Referer fallback when Origin is absent).
       Never trusts the Host header and rejects missing/untrusted origin metadata.
    2. Signed double-submit CSRF validation (cookie + X-CSRF-Token header verified via
       constant-time HMAC verification).

    Both checks are enforced independently; passing one check never bypasses the other.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "GET").upper()
        if method not in _UNSAFE_METHODS:
            await self.app(scope, receive, send)
            return

        request = Request(scope, receive=receive)

        # 1. Explicit trusted Origin validation (independent of CORS and CSRF)
        origin_header = request.headers.get("origin")
        referer_header = request.headers.get("referer")
        if not validate_request_origin(
            origin_header=origin_header,
            referer_header=referer_header,
            trusted_origins=settings.trusted_origins_set,
        ):
            response = JSONResponse(
                status_code=403,
                content={"detail": "Untrusted or missing request origin"},
            )
            await response(scope, receive, send)
            return

        # 2. Signed double-submit CSRF validation (independent of Origin and CORS)
        csrf_cookie = request.cookies.get(settings.CSRF_COOKIE_NAME)
        csrf_header = request.headers.get(settings.CSRF_HEADER_NAME)
        if not verify_csrf_tokens(csrf_cookie, csrf_header):
            response = JSONResponse(
                status_code=403,
                content={"detail": "CSRF validation failed"},
            )
            await response(scope, receive, send)
            return

        await self.app(scope, receive, send)


def create_application() -> FastAPI:
    docs_enabled = not settings.is_production
    application = FastAPI(
        title=settings.APP_NAME,
        debug=settings.DEBUG,
        openapi_url=f"{settings.API_V1_STR}/openapi.json" if docs_enabled else None,
        docs_url=f"{settings.API_V1_STR}/docs" if docs_enabled else None,
        redoc_url=f"{settings.API_V1_STR}/redoc" if docs_enabled else None,
    )

    # Middleware runs outermost-last when added via add_middleware:
    # Request flow: TrustedHostMiddleware -> CORSMiddleware -> OriginAndCSRFMiddleware -> Router
    application.add_middleware(OriginAndCSRFMiddleware)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", settings.CSRF_HEADER_NAME],
    )

    application.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=settings.TRUSTED_HOSTS,
    )

    # Register API routers
    application.include_router(api_router, prefix=settings.API_V1_STR)

    @application.get("/")
    async def root():
        return {
            "message": f"Welcome to {settings.APP_NAME} API",
            "docs": f"{settings.API_V1_STR}/docs",
            "health": f"{settings.API_V1_STR}/health",
        }

    return application


app = create_application()
