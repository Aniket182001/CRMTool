"""Per-user WhatsApp and Email message template endpoints."""
import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import asc, desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import get_current_user
from app.core.database import get_db
from app.models.crm import User, UserMessageTemplate, utc_now
from app.schemas.template import (
    MessageTemplateCreate,
    MessageTemplateDeleteResponse,
    MessageTemplateListResponse,
    MessageTemplateResponse,
    MessageTemplateUpdate,
    TemplateChannel,
)

router = APIRouter()


async def _get_owned_template_or_404(
    template_id: uuid.UUID,
    user_id: uuid.UUID,
    db: AsyncSession,
) -> UserMessageTemplate:
    """Fetch a message template owned strictly by user_id or raise 404."""
    stmt = select(UserMessageTemplate).where(
        UserMessageTemplate.id == template_id,
        UserMessageTemplate.user_id == user_id,
    )
    result = await db.execute(stmt)
    template = result.scalar_one_or_none()
    if template is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found",
        )
    return template


@router.get(
    "",
    response_model=MessageTemplateListResponse,
    summary="List current user's message templates",
)
async def list_templates(
    channel: Optional[TemplateChannel] = Query(
        default=None,
        description="Optional channel filter: whatsapp or email",
    ),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageTemplateListResponse:
    """Return all message templates owned by the authenticated user."""
    stmt = select(UserMessageTemplate).where(
        UserMessageTemplate.user_id == current_user.id
    )
    if channel is not None:
        stmt = stmt.where(UserMessageTemplate.channel == channel.value)

    stmt = stmt.order_by(
        desc(UserMessageTemplate.updated_at),
        asc(UserMessageTemplate.name),
    )

    result = await db.execute(stmt)
    items = list(result.scalars().all())
    return MessageTemplateListResponse(
        items=[MessageTemplateResponse.model_validate(item) for item in items],
        total=len(items),
    )


@router.post(
    "",
    response_model=MessageTemplateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new message template",
)
async def create_template(
    payload: MessageTemplateCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageTemplateResponse:
    """Create a WhatsApp or Email template owned by the authenticated user."""
    subject = None if payload.channel == TemplateChannel.WHATSAPP else payload.subject
    template = UserMessageTemplate(
        user_id=current_user.id,
        channel=payload.channel.value,
        name=payload.name,
        subject=subject,
        body=payload.body,
    )
    db.add(template)
    await db.commit()
    await db.refresh(template)
    return MessageTemplateResponse.model_validate(template)


@router.patch(
    "/{template_id}",
    response_model=MessageTemplateResponse,
    summary="Update a message template",
)
async def update_template(
    template_id: uuid.UUID,
    payload: MessageTemplateUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageTemplateResponse:
    """Update a message template owned by the authenticated user."""
    template = await _get_owned_template_or_404(template_id, current_user.id, db)

    update_fields = payload.model_fields_set
    if "channel" in update_fields and payload.channel is not None:
        template.channel = payload.channel.value
    if "name" in update_fields and payload.name is not None:
        template.name = payload.name
    if "body" in update_fields and payload.body is not None:
        template.body = payload.body
    if "subject" in update_fields:
        template.subject = payload.subject

    # WhatsApp templates never retain a subject
    if template.channel == TemplateChannel.WHATSAPP.value:
        template.subject = None

    if update_fields:
        template.updated_at = utc_now()

    await db.commit()
    await db.refresh(template)
    return MessageTemplateResponse.model_validate(template)


@router.delete(
    "/{template_id}",
    response_model=MessageTemplateDeleteResponse,
    summary="Delete a message template",
)
async def delete_template(
    template_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MessageTemplateDeleteResponse:
    """Delete a message template owned by the authenticated user."""
    template = await _get_owned_template_or_404(template_id, current_user.id, db)
    deleted_id = template.id
    await db.delete(template)
    await db.commit()
    return MessageTemplateDeleteResponse(id=deleted_id)
