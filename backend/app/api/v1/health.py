"""Health and system inspection router."""
import logging
from fastapi import APIRouter, Depends, status
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.core.config import settings
from app.core.database import get_db

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)):
    """Backend service and database connectivity health check."""
    try:
        await db.execute(text("SELECT 1"))
        return {
            "status": "healthy",
            "service": settings.APP_NAME,
            "environment": settings.ENVIRONMENT,
            "database": "connected",
        }
    except Exception as e:
        logger.error("Database connectivity probe failed: %s", type(e).__name__)
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={
                "status": "unavailable",
                "service": settings.APP_NAME,
                "environment": settings.ENVIRONMENT,
                "database": "unreachable",
            },
        )
