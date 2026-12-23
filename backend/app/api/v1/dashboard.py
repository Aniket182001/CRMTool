"""Single-system Dashboard Metrics API endpoints."""
import logging
from datetime import date, datetime, timedelta, timezone
from typing import Dict, List, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import (
    get_current_system_membership,
    get_current_user,
    require_system_admin,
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
    DashboardAnalyticsFilterQuery,
    DashboardAnalyticsResponse,
    DashboardMetricsResponse,
    DateRangePreset,
    FollowUpFilterOption,
    FollowUpMetrics,
    LeadTotals,
    ManagementReportPdfRequest,
    OwnerLeadMetric,
    TrendGranularity,
)
from app.schemas.lead import LeadStatus
from app.services.analytics import build_dashboard_analytics
from app.services.management_report import generate_management_report_pdf

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/dashboard",
    tags=["Dashboard"],
)


@router.get(
    "/metrics",
    response_model=DashboardMetricsResponse,
    summary="Get ERP dashboard metrics",
)
@router.get(
    "/metrics/",
    response_model=DashboardMetricsResponse,
    include_in_schema=False,
)
async def get_dashboard_metrics(
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> DashboardMetricsResponse:
    """Retrieve aggregate metrics for the ERP dashboard.

    - Excludes archived leads (archived_at IS NOT NULL) from all metrics.
    - System admins see metrics across all active leads and an owner breakdown.
    - Regular users see metrics computed strictly from visible leads (owned + explicitly shared).
    """
    system_id = membership.organization_id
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
        .where(Lead.organization_id == system_id)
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
        .where(Lead.organization_id == system_id)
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
                    Lead.organization_id == system_id,
                    Lead.archived_at.is_(None),
                ),
            )
            .where(
                OrganizationMembership.organization_id == system_id,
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
        lead_totals=lead_totals,
        follow_up_metrics=follow_up_metrics,
        user_owned_leads=scalars.user_owned,
        owner_breakdown=owner_breakdown,
    )


@router.get(
    "/analytics",
    response_model=DashboardAnalyticsResponse,
    summary="Get full interactive ERP dashboard analytics",
)
async def get_dashboard_analytics(
    date_preset: DateRangePreset = Query(default="last_30_days"),
    start_date: Optional[date] = Query(default=None),
    end_date: Optional[date] = Query(default=None),
    timezone_name: str = Query(default="Asia/Kolkata", alias="timezone"),
    granularity: TrendGranularity = Query(default="daily"),
    status_filters: List[str] = Query(default=[], alias="status"),
    owner_id: List[uuid.UUID] = Query(default=[]),
    source: List[str] = Query(default=[]),
    service_type: List[str] = Query(default=[]),
    course: List[str] = Query(default=[]),
    corporate_service: List[str] = Query(default=[]),
    follow_up_status: List[FollowUpFilterOption] = Query(default=[]),
    city: List[str] = Query(default=[]),
    state: List[str] = Query(default=[]),
    payment_status: List[str] = Query(default=[]),
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
):
    """Compute filtered analytics strictly within the caller's permission boundaries.

    Regular users NEVER receive financial metrics or system-wide team performance data.
    """
    filter_query = DashboardAnalyticsFilterQuery(
        date_preset=date_preset,
        start_date=start_date,
        end_date=end_date,
        timezone=timezone_name,
        granularity=granularity,
        statuses=status_filters,
        owner_ids=owner_id,
        sources=source,
        service_types=service_type,
        courses=course,
        corporate_services=corporate_service,
        follow_up_statuses=follow_up_status,
        cities=city,
        states=state,
        payment_statuses=payment_status,
    )
    try:
        payload = await build_dashboard_analytics(
            db,
            system_id=membership.organization_id,
            current_user=current_user,
            membership=membership,
            filters=filter_query,
        )
    except PermissionError as exc:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(exc),
        ) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    if not payload.is_admin:
        # Omit restricted admin-only fields completely from regular-user JSON responses.
        clean_dict = payload.model_dump(
            mode="json",
            exclude={
                "financial_analytics": True,
                "team_performance": True,
                "filter_options": {"payment_statuses"},
            },
        )
        return JSONResponse(content=clean_dict)

    return payload


@router.post(
    "/report/pdf",
    summary="Generate and download an executive PDF management report (Admin only)",
)
async def download_management_report_pdf(
    payload: ManagementReportPdfRequest,
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(require_system_admin),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Render a selectable-text corporate A4 PDF Management Report strictly for system admins."""
    try:
        pdf_bytes, filename, _analytics = await generate_management_report_pdf(
            db,
            system_id=membership.organization_id,
            actor=current_user,
            membership=membership,
            request=payload,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Report-Filename": filename,
        },
    )
