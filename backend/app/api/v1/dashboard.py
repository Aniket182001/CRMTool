"""Organization Dashboard Metrics API endpoints."""
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional

from fastapi import APIRouter, Depends
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import (
    get_current_org_membership,
    get_current_user,
)
from app.core.database import get_db
from app.models.crm import (
    Lead,
    LeadAccess,
    MembershipStatus,
    OrganizationMembership,
    OrgRole,
    User,
)
from app.schemas.dashboard import (
    DashboardMetricsResponse,
    FollowUpMetrics,
    LeadTotals,
    OwnerLeadMetric,
)
from app.schemas.lead import LeadStatus

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/organizations/{organization_id}/dashboard",
    tags=["Dashboard"],
)


@router.get(
    "/metrics",
    response_model=DashboardMetricsResponse,
    summary="Get organization dashboard metrics",
)
@router.get(
    "/metrics/",
    response_model=DashboardMetricsResponse,
    include_in_schema=False,
)
async def get_dashboard_metrics(
    organization_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_org_membership),
    db: AsyncSession = Depends(get_db),
) -> DashboardMetricsResponse:
    """Retrieve aggregate metrics for the organization dashboard.

    - Excludes archived leads (archived_at IS NOT NULL) from all metrics.
    - Org Admins see organization-wide metrics and an owner breakdown of active members.
    - Regular members see metrics computed strictly from visible leads (owned + explicitly shared).
    - Uses rolling UTC windows for 7-day and 30-day creation windows.
    - Uses exact UTC boundary semantics for upcoming and overdue follow-ups.
    """
    now_utc = datetime.now(timezone.utc)
    seven_days_ago = now_utc - timedelta(days=7)
    thirty_days_ago = now_utc - timedelta(days=30)

    is_admin = (membership.role == OrgRole.ADMIN.value)

    # 1. Scalar totals query
    scalars_stmt = (
        select(
            func.count(Lead.id).label("total_active"),
            func.count(case((Lead.created_at >= seven_days_ago, Lead.id), else_=None)).label("created_7d"),
            func.count(case((Lead.created_at >= thirty_days_ago, Lead.id), else_=None)).label("created_30d"),
            func.count(case((and_(Lead.next_follow_up.is_not(None), Lead.next_follow_up >= now_utc), Lead.id), else_=None)).label("upcoming"),
            func.count(case((and_(Lead.next_follow_up.is_not(None), Lead.next_follow_up < now_utc), Lead.id), else_=None)).label("overdue"),
            func.count(case((Lead.next_follow_up.is_(None), Lead.id), else_=None)).label("unscheduled"),
            func.count(case((Lead.owner_id == current_user.id, Lead.id), else_=None)).label("user_owned"),
        )
        .where(Lead.organization_id == organization_id)
        .where(Lead.archived_at.is_(None))
    )

    if not is_admin:
        shared_subquery = select(LeadAccess.lead_id).where(LeadAccess.user_id == current_user.id)
        scalars_stmt = scalars_stmt.where(
            or_(
                Lead.owner_id == current_user.id,
                Lead.id.in_(shared_subquery),
            )
        )

    scalars_res = await db.execute(scalars_stmt)
    scalars = scalars_res.one()

    # 2. Canonical Status grouping query
    status_stmt = (
        select(Lead.status, func.count(Lead.id))
        .where(Lead.organization_id == organization_id)
        .where(Lead.archived_at.is_(None))
    )
    if not is_admin:
        shared_subquery = select(LeadAccess.lead_id).where(LeadAccess.user_id == current_user.id)
        status_stmt = status_stmt.where(
            or_(
                Lead.owner_id == current_user.id,
                Lead.id.in_(shared_subquery),
            )
        )
    status_stmt = status_stmt.group_by(Lead.status)
    status_res = await db.execute(status_stmt)

    by_status: Dict[str, int] = {s.value: 0 for s in LeadStatus}
    for st_val, count in status_res.all():
        by_status[st_val] = count

    # 3. Owner breakdown (Admins only)
    owner_breakdown: Optional[List[OwnerLeadMetric]] = None
    if is_admin:
        owner_stmt = (
            select(
                User.id,
                User.name,
                User.email,
                func.count(Lead.id).label("lead_count"),
            )
            .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
            .outerjoin(
                Lead,
                and_(
                    Lead.owner_id == User.id,
                    Lead.organization_id == organization_id,
                    Lead.archived_at.is_(None),
                ),
            )
            .where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE.value,
                User.is_active.is_(True),
            )
            .group_by(User.id, User.name, User.email)
            .order_by(func.count(Lead.id).desc(), User.name.asc())
        )
        owner_res = await db.execute(owner_stmt)
        owner_breakdown = [
            OwnerLeadMetric(
                user_id=row.id,
                name=row.name,
                email=row.email,
                lead_count=row.lead_count,
                user_name=row.name,
                user_email=row.email,
            )
            for row in owner_res.all()
        ]

    lead_totals = LeadTotals(
        total_active=scalars.total_active,
        by_status=by_status,
        status_breakdown=by_status,
        created_last_7_days=scalars.created_7d,
        created_last_30_days=scalars.created_30d,
    )

    follow_up_metrics = FollowUpMetrics(
        upcoming=scalars.upcoming,
        overdue=scalars.overdue,
        unscheduled=scalars.unscheduled,
        upcoming_follow_ups=scalars.upcoming,
        overdue_follow_ups=scalars.overdue,
        unscheduled_follow_ups=scalars.unscheduled,
    )

    return DashboardMetricsResponse(
        organization_id=organization_id,
        lead_totals=lead_totals,
        follow_up_metrics=follow_up_metrics,
        user_owned_leads=scalars.user_owned,
        owner_breakdown=owner_breakdown,
    )
