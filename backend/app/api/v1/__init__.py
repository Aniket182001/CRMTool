"""API v1 router registry."""
from fastapi import APIRouter
from app.api.v1.health import router as health_router
from app.api.v1.auth import router as auth_router
from app.api.v1.leads import router as leads_router
from app.api.v1.dashboard import router as dashboard_router
from app.api.v1.email_lists import router as email_lists_router
from app.api.v1.notifications import router as notifications_router
from app.api.v1.organizations import router as organizations_router
from app.api.v1.templates import router as templates_router

api_router = APIRouter()
api_router.include_router(health_router, tags=["Health"])
api_router.include_router(auth_router, prefix="/auth", tags=["Auth"])
api_router.include_router(organizations_router)
api_router.include_router(leads_router)
api_router.include_router(dashboard_router)
api_router.include_router(notifications_router)
api_router.include_router(templates_router, prefix="/templates", tags=["Templates"])
api_router.include_router(email_lists_router, prefix="/email-lists", tags=["Email Lists"])
