"""Per-user saved email list endpoints for bulk Outlook messaging."""
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import asc, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.database import get_db
from app.models.crm import User, UserEmailList, utc_now
from app.schemas.email_list import (
    EmailListCollectionResponse,
    EmailListCreate,
    EmailListDeleteResponse,
    EmailListResponse,
    EmailListUpdate,
)

router = APIRouter()


async def _get_owned_email_list_or_404(
    list_id: uuid.UUID,
    user_id: uuid.UUID,
    db: AsyncSession,
) -> UserEmailList:
    """Fetch a saved email list owned strictly by user_id or raise 404."""
    stmt = select(UserEmailList).where(
        UserEmailList.id == list_id,
        UserEmailList.user_id == user_id,
    )
    result = await db.execute(stmt)
    email_list = result.scalar_one_or_none()
    if email_list is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Email list not found",
        )
    return email_list


@router.get(
    "",
    response_model=EmailListCollectionResponse,
    summary="List current user's saved email lists",
)
async def list_email_lists(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EmailListCollectionResponse:
    """Return all saved email lists owned by the authenticated user."""
    stmt = (
        select(UserEmailList)
        .where(UserEmailList.user_id == current_user.id)
        .order_by(desc(UserEmailList.updated_at), asc(UserEmailList.name))
    )
    result = await db.execute(stmt)
    items = list(result.scalars().all())
    return EmailListCollectionResponse(
        items=[EmailListResponse.model_validate(item) for item in items],
        total=len(items),
    )


@router.post(
    "",
    response_model=EmailListResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new saved email list",
)
async def create_email_list(
    payload: EmailListCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EmailListResponse:
    """Create a saved email list owned by the authenticated user."""
    email_list = UserEmailList(
        user_id=current_user.id,
        name=payload.name,
        emails=list(payload.emails),
    )
    db.add(email_list)
    await db.commit()
    await db.refresh(email_list)
    return EmailListResponse.model_validate(email_list)


@router.patch(
    "/{list_id}",
    response_model=EmailListResponse,
    summary="Update a saved email list",
)
async def update_email_list(
    list_id: uuid.UUID,
    payload: EmailListUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EmailListResponse:
    """Update a saved email list owned by the authenticated user."""
    email_list = await _get_owned_email_list_or_404(list_id, current_user.id, db)

    update_fields = payload.model_fields_set
    if "name" in update_fields and payload.name is not None:
        email_list.name = payload.name
    if "emails" in update_fields and payload.emails is not None:
        email_list.emails = list(payload.emails)

    if update_fields:
        email_list.updated_at = utc_now()

    await db.commit()
    await db.refresh(email_list)
    return EmailListResponse.model_validate(email_list)


@router.delete(
    "/{list_id}",
    response_model=EmailListDeleteResponse,
    summary="Delete a saved email list",
)
async def delete_email_list(
    list_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EmailListDeleteResponse:
    """Delete a saved email list owned by the authenticated user."""
    email_list = await _get_owned_email_list_or_404(list_id, current_user.id, db)
    deleted_id = email_list.id
    await db.delete(email_list)
    await db.commit()
    return EmailListDeleteResponse(email_list_id=deleted_id)
