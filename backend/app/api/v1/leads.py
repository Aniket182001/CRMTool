"""Lead API endpoints and organization-scoped query helpers.

Phase 4.2 Endpoints:
- POST   /api/v1/organizations/{organization_id}/leads
         Creates a lead within the organization. Admin may assign owner_id.
- GET    /api/v1/organizations/{organization_id}/leads
         Lists leads scoped to organization and user permissions.

Phase 4.3 Endpoints:
- GET    /api/v1/organizations/{organization_id}/leads/{lead_id}
         Retrieves an individual lead by ID.
- PATCH  /api/v1/organizations/{organization_id}/leads/{lead_id}
         Partially updates an individual lead by ID.

Phase 5 Endpoints:
- GET    /api/v1/organizations/{organization_id}/leads/{lead_id}/access
         Lists explicit access grants for a lead.
- PUT    /api/v1/organizations/{organization_id}/leads/{lead_id}/access/{user_id}
         Grants or updates explicit lead access (idempotent upsert).
- DELETE /api/v1/organizations/{organization_id}/leads/{lead_id}/access/{user_id}
         Revokes explicit lead access from a user.
- PATCH  /api/v1/organizations/{organization_id}/leads/{lead_id}/owner
         Transfers lead ownership to another active member.
"""
import enum
import logging
import re
import uuid
from datetime import datetime, timezone
import json
from typing import Dict, List, Literal, Optional, Union

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile, status
from starlette import status as http_status
from sqlalchemy import DateTime, Select, String, cast, delete, func, literal, null, or_, select, union_all
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.deps import (
    get_current_system_membership,
    get_current_user,
    require_lead_edit,
    require_lead_owner_or_admin,
    require_lead_view,
    require_system_admin,
)
from app.core.course_catalog import ensure_system_courses_seeded, normalize_course_name
from app.core.database import get_db
from app.models.crm import (
    CompatibleJSON,
    Course,
    Lead,
    LeadAccess,
    LeadActivity,
    LeadComment,
    LeadPaymentStatus,
    LeadService,
    MembershipStatus,
    OrganizationMembership,
    OrgRole,
    User,
)
from app.schemas.bulk_import import (
    BulkActiveUserOption,
    BulkImportCommitRequest,
    BulkImportCommitResponse,
    BulkImportPreviewResponse,
)
from app.schemas.export import ExportMetadataResponse, LeadExportRequest
from app.schemas.lead import (
    CourseCreateRequest,
    CourseItemResponse,
    FollowUpStatus,
    LeadAccessGrantRequest,
    LeadAccessItemResponse,
    LeadAccessRevokeResponse,
    LeadCommentCreate,
    LeadCreate,
    LeadListResponse,
    LeadOwnerTransferRequest,
    LeadResponse,
    LeadServiceCreate,
    LeadServiceDeleteResponse,
    LeadServiceItemResponse,
    LeadServiceListResponse,
    LeadStatus,
    LeadTimelineItemResponse,
    LeadTimelineResponse,
    LeadUpdate,
    UniversalLeadSearchItem,
    UniversalLeadSearchResponse,
)
from app.services.bulk_import import (
    build_bulk_leads_template_bytes,
    commit_bulk_leads,
    preview_bulk_leads_workbook,
)
from app.services.export import generate_leads_export, get_export_metadata
from app.services.notifications import (
    enqueue_notifications,
    format_lead_label,
    get_lead_notification_recipients,
)

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/leads",
    tags=["Leads"],
)


# ---------------------------------------------------------------------------
# Organization-Scoped Query Helpers
# ---------------------------------------------------------------------------

def build_lead_scoped_query(organization_id: uuid.UUID, lead_id: uuid.UUID) -> Select:
    """Build a select query strictly scoped to an organization and lead ID.

    Guarantees that queries never look up a lead without enforcing the
    organization tenant boundary.
    """
    return select(Lead).where(
        Lead.id == lead_id,
        Lead.organization_id == organization_id,
    )


def parse_aware_datetime(dt_val: Union[str, datetime, None], param_name: str) -> Optional[datetime]:
    """Parse an ISO 8601 datetime string, reject naive datetimes with HTTP 422, and normalize to UTC."""
    if dt_val is None:
        return None
    if isinstance(dt_val, datetime):
        if dt_val.tzinfo is None or dt_val.tzinfo.utcoffset(dt_val) is None:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"{param_name} must be timezone-aware (e.g. ISO 8601 with timezone offset).",
            )
        return dt_val.astimezone(timezone.utc)
    raw = str(dt_val).strip()
    if not raw:
        return None
    try:
        normalized_str = raw[:-1] + "+00:00" if raw.endswith("Z") or raw.endswith("z") else raw
        parsed = datetime.fromisoformat(normalized_str)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid {param_name} format. Must be a valid ISO 8601 string.",
        )
    if parsed.tzinfo is None or parsed.tzinfo.utcoffset(parsed) is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"{param_name} must be timezone-aware (e.g. ISO 8601 with timezone offset).",
        )
    return parsed.astimezone(timezone.utc)


def escape_like_term(term: str) -> str:
    """Escape SQL LIKE/ILIKE wildcards (%, _, \\) for literal substring matching."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


_SEQUENTIAL_LEAD_CODE_RE = re.compile(r"^LD(\d+)$", re.IGNORECASE)
_SEARCH_LEAD_CODE_EXACT_RE = re.compile(r"^LD\d{4,}$", re.IGNORECASE)
_SEARCH_LEAD_CODE_PARTIAL_RE = re.compile(r"^LD\d{1,3}$", re.IGNORECASE)


def format_lead_code(sequence_number: int) -> str:
    """Format sequential per-organization Lead ID as LD0001..LD9999, expanding to 5+ digits past 9999."""
    if sequence_number < 1:
        raise ValueError("Lead ID sequence number must be >= 1")
    return f"LD{sequence_number:04d}"


async def generate_next_lead_code(
    db: AsyncSession,
    organization_id: uuid.UUID,
    min_sequence: int = 1,
) -> tuple[str, int]:
    """Compute the next sequential LD[XXXX] Lead ID within an organization."""
    rows = (
        await db.execute(
            select(Lead.lead_code).where(
                Lead.organization_id == organization_id,
                Lead.lead_code.isnot(None),
            )
        )
    ).scalars().all()
    max_seq = 0
    for code in rows:
        if not code:
            continue
        match = _SEQUENTIAL_LEAD_CODE_RE.fullmatch(code.strip())
        if match:
            seq = int(match.group(1))
            if seq > max_seq:
                max_seq = seq
    next_seq = max(max_seq + 1, min_sequence)
    return format_lead_code(next_seq), next_seq


def _can_match_lead_code(term: str) -> bool:
    """Allow Lead ID matching in org-scoped search for LD + digits (exact 4+ or partial 1-3 digits)."""
    cleaned = term.strip()
    return bool(
        _SEARCH_LEAD_CODE_EXACT_RE.fullmatch(cleaned)
        or _SEARCH_LEAD_CODE_PARTIAL_RE.fullmatch(cleaned)
    )


def _normalized_phone_expr(col):
    """Strip common formatting characters from a phone column for digit-substring matching."""
    expr = col
    for ch in (" ", "-", "(", ")", ".", "+"):
        expr = func.replace(expr, ch, "")
    return expr


def _digits_only(value: Optional[str]) -> str:
    if not value:
        return ""
    return "".join(ch for ch in value if ch.isdigit())


def _classify_universal_query(raw_query: str) -> Optional[Literal["phone", "email", "lead_id"]]:
    """Classify a universal search string strictly as email, phone, or lead_id."""
    q = raw_query.strip()
    if not q:
        return None
    if "@" in q:
        non_at = q.replace("@", "").replace(".", "").strip()
        if len(non_at) >= 3:
            return "email"
        return None
    if re.fullmatch(r"\+?[\d\s\-().]+", q):
        if len(_digits_only(q)) >= 5:
            return "phone"
        return None
    try:
        uuid.UUID(q)
        return "lead_id"
    except ValueError:
        pass
    if _SEARCH_LEAD_CODE_EXACT_RE.fullmatch(q):
        return "lead_id"
    return None


SORT_COLUMN_MAP = {
    "created_at": Lead.created_at,
    "updated_at": Lead.updated_at,
    "first_name": Lead.first_name,
    "last_name": Lead.last_name,
    "next_follow_up": Lead.next_follow_up,
    "status": Lead.status,
    "archived_at": Lead.archived_at,
}


def build_org_leads_query(
    organization_id: uuid.UUID,
    user_id: uuid.UUID,
    is_admin: bool,
    follow_up_status: str = "all",
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
    now_utc: Optional[datetime] = None,
    search: Optional[str] = None,
    status: Optional[str] = None,
    owner_id: Optional[uuid.UUID] = None,
    source: Optional[str] = None,
    course: Optional[str] = None,
    company: Optional[str] = None,
    archived: bool = False,
) -> Select:
    """Build the base select query for listing an organization's leads.

    - Org Admins see all leads belonging to organization_id.
    - Regular members see only leads belonging to organization_id where they
      are the owner OR have an explicit LeadAccess grant.
    - Returns active leads by default (archived_at IS NULL) or archived leads (archived_at IS NOT NULL) when archived=True.
    - Supports follow-up state filtering ('upcoming', 'overdue', 'all') and
      timezone-aware date ranges on next_follow_up.
    - Supports case-insensitive multi-field search and field filters (status, owner, source, course, company).
    """
    base_query = select(Lead).where(Lead.organization_id == organization_id)

    # Archive state filter
    if archived:
        base_query = base_query.where(Lead.archived_at.is_not(None))
    else:
        base_query = base_query.where(Lead.archived_at.is_(None))

    if not is_admin:
        # Non-admin visibility: owned leads or shared access
        shared_subquery = select(LeadAccess.lead_id).where(LeadAccess.user_id == user_id)
        base_query = base_query.where(
            or_(
                Lead.owner_id == user_id,
                Lead.id.in_(shared_subquery),
            )
        )

    if now_utc is None:
        now_utc = datetime.now(timezone.utc)

    status_clean = follow_up_status.lower().strip() if follow_up_status else "all"

    if status_clean == "upcoming":
        base_query = base_query.where(
            Lead.next_follow_up.is_not(None),
            Lead.next_follow_up >= now_utc,
        )
    elif status_clean == "overdue":
        base_query = base_query.where(
            Lead.next_follow_up.is_not(None),
            Lead.next_follow_up < now_utc,
        )

    if start_date is not None:
        base_query = base_query.where(
            Lead.next_follow_up.is_not(None),
            Lead.next_follow_up >= start_date,
        )

    if end_date is not None:
        base_query = base_query.where(
            Lead.next_follow_up.is_not(None),
            Lead.next_follow_up <= end_date,
        )

    # 1. Search filter: case-insensitive literal substring across contact, profile, service, and lead code fields
    if search and search.strip():
        term = search.strip()
        escaped_term = escape_like_term(term)
        pattern = f"%{escaped_term}%"
        search_predicates = [
            Lead.first_name.ilike(pattern, escape="\\"),
            Lead.last_name.ilike(pattern, escape="\\"),
            Lead.email.ilike(pattern, escape="\\"),
            Lead.phone_1.ilike(pattern, escape="\\"),
            Lead.phone_2.ilike(pattern, escape="\\"),
            Lead.occupation.ilike(pattern, escape="\\"),
            Lead.company_institute.ilike(pattern, escape="\\"),
            Lead.course.ilike(pattern, escape="\\"),
            Lead.specialization.ilike(pattern, escape="\\"),
            Lead.degree_field.ilike(pattern, escape="\\"),
            Lead.role.ilike(pattern, escape="\\"),
            Lead.service_type.ilike(pattern, escape="\\"),
            Lead.service_name.ilike(pattern, escape="\\"),
            Lead.source_project.ilike(pattern, escape="\\"),
        ]
        if _SEARCH_LEAD_CODE_EXACT_RE.fullmatch(term):
            search_predicates.append(func.upper(Lead.lead_code) == term.upper())
        elif _SEARCH_LEAD_CODE_PARTIAL_RE.fullmatch(term):
            search_predicates.append(
                Lead.lead_code.ilike(f"{escape_like_term(term)}%", escape="\\")
            )
        try:
            parsed_uuid = uuid.UUID(term)
            search_predicates.append(Lead.id == parsed_uuid)
        except ValueError:
            pass
        base_query = base_query.where(or_(*search_predicates))

    # 2. Status filter: exact matching on canonical LeadStatus
    if status is not None:
        base_query = base_query.where(Lead.status == status)

    # 3. Owner filter: exact matching on owner_id
    if owner_id is not None:
        base_query = base_query.where(Lead.owner_id == owner_id)

    # 4. Source/project filter: case-insensitive exact matching
    if source and source.strip():
        base_query = base_query.where(func.lower(Lead.source_project) == source.strip().lower())

    # 5. Course filter: case-insensitive exact matching
    if course and course.strip():
        base_query = base_query.where(func.lower(Lead.course) == course.strip().lower())

    # 6. Company/institute filter: case-insensitive exact matching
    if company and company.strip():
        base_query = base_query.where(func.lower(Lead.company_institute) == company.strip().lower())

    return base_query


async def get_lead_in_org(
    db: AsyncSession,
    organization_id: uuid.UUID,
    lead_id: uuid.UUID,
) -> Optional[Lead]:
    """Execute a query to retrieve a single lead strictly within an organization."""
    stmt = build_lead_scoped_query(organization_id=organization_id, lead_id=lead_id)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


def _resolve_initial_lead_service_name(
    service_type: Optional[str],
    course: Optional[str],
    service_name: Optional[str],
) -> Optional[str]:
    clean_type = service_type.strip() if service_type else ""
    if clean_type == "Training":
        return course.strip() if course and course.strip() else None
    if clean_type == "Corporate":
        return service_name.strip() if service_name and service_name.strip() else None
    return clean_type or None


async def _validate_training_course_selection(
    db: AsyncSession,
    *,
    system_id: uuid.UUID,
    is_admin: bool,
    course_value: Optional[str],
    existing_course: Optional[str] = None,
) -> Optional[str]:
    """Resolve a Training course against the shared catalogue and enforce admin-only additions."""
    if not course_value or not course_value.strip():
        return None
    display_name, norm_key = normalize_course_name(course_value)
    if existing_course is not None and existing_course.strip():
        _, existing_norm = normalize_course_name(existing_course)
        if existing_norm == norm_key:
            return existing_course

    await ensure_system_courses_seeded(db, system_id=system_id)
    matched = (
        await db.execute(
            select(Course).where(
                Course.organization_id == system_id,
                Course.normalized_name == norm_key,
            )
        )
    ).scalar_one_or_none()
    if matched is not None:
        return matched.name

    if not is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Selected course is not in the shared catalogue. Only admins of the system can add new courses.",
        )
    return display_name


async def _serialize_leads(
    leads: List[Lead],
    current_user: User,
    membership: OrganizationMembership,
    db: AsyncSession,
) -> List[LeadResponse]:
    """Serialize Lead ORM objects with server-computed current_user_permission without N+1 queries."""
    if not leads:
        return []

    is_admin = (membership.role == OrgRole.ADMIN.value)
    access_map: Dict[uuid.UUID, str] = {}

    if not is_admin:
        non_owned_ids = [lead.id for lead in leads if lead.owner_id != current_user.id]
        if non_owned_ids:
            acc_res = await db.execute(
                select(LeadAccess.lead_id, LeadAccess.permission).where(
                    LeadAccess.user_id == current_user.id,
                    LeadAccess.lead_id.in_(non_owned_ids),
                )
            )
            access_map = {row.lead_id: row.permission for row in acc_res.all()}

    serialized: List[LeadResponse] = []
    for lead in leads:
        perm: Optional[Literal["ADMIN", "OWNER", "EDIT", "VIEW"]]
        if is_admin:
            perm = "ADMIN"
        elif lead.owner_id == current_user.id:
            perm = "OWNER"
        else:
            raw_perm = access_map.get(lead.id)
            perm = raw_perm if raw_perm in ("EDIT", "VIEW") else None

        resp = LeadResponse.model_validate(lead)
        resp.current_user_permission = perm
        if not is_admin:
            resp.payment_status = None
            resp.payment_paid_amount = None
            resp.payment_remaining_amount = None
            resp.payment_total_amount = None
            resp.payment_updated_at = None
        serialized.append(resp)

    return serialized


async def _serialize_lead(
    lead: Lead,
    current_user: User,
    membership: OrganizationMembership,
    db: AsyncSession,
) -> LeadResponse:
    """Serialize a single Lead ORM object with server-computed current_user_permission."""
    items = await _serialize_leads([lead], current_user, membership, db)
    return items[0]


# ---------------------------------------------------------------------------
# Phase 4.2 Endpoints: Lead Creation & Listing
# ---------------------------------------------------------------------------


@router.post(
    "",
    response_model=LeadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new lead",
)
@router.post(
    "/",
    response_model=LeadResponse,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
async def create_lead(
    body: LeadCreate,
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> LeadResponse:
    """Create a new lead in the ERP system.

    - By default, owner is assigned to current_user.
    - System admins may optionally assign owner_id to another active user.
    - Non-admins attempting to supply owner_id receive HTTP 403 Forbidden.
    - Invalid, inactive, or suspended owner_id receives HTTP 400 Bad Request.
    """
    system_id = membership.organization_id
    is_admin = (membership.role == OrgRole.ADMIN.value)
    has_payment_fields = any(
        val is not None
        for val in (
            body.payment_status,
            body.payment_paid_amount,
            body.payment_remaining_amount,
        )
    )
    if not is_admin:
        if has_payment_fields:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only admins of the system are permitted to set payment details",
            )

    if is_admin and body.status == LeadStatus.ENROLLED and body.payment_status is None:
        raise HTTPException(
            status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Specify whether payment is 100% complete or has an amount remaining when enrolling a lead.",
        )

    target_owner_id = current_user.id

    if body.owner_id is not None:
        if membership.role != OrgRole.ADMIN.value:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only admins of the system can assign leads to other users",
            )
        target_membership_stmt = (
            select(OrganizationMembership)
            .join(User, OrganizationMembership.user_id == User.id)
            .where(
                OrganizationMembership.organization_id == system_id,
                OrganizationMembership.user_id == body.owner_id,
                OrganizationMembership.status == MembershipStatus.ACTIVE.value,
                User.is_active.is_(True),
            )
        )
        target_membership_res = await db.execute(target_membership_stmt)
        target_membership = target_membership_res.scalar_one_or_none()
        if target_membership is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Assigned owner must be an active user in the system",
            )
        target_owner_id = body.owner_id

    lead_data = body.model_dump(exclude={"owner_id"})
    for key, val in lead_data.items():
        if isinstance(val, enum.Enum):
            lead_data[key] = val.value

    if lead_data.get("service_type") == "Training" and lead_data.get("course"):
        lead_data["course"] = await _validate_training_course_selection(
            db,
            system_id=system_id,
            is_admin=is_admin,
            course_value=lead_data["course"],
        )

    if has_payment_fields:
        if lead_data.get("payment_status") is None:
            rem_val = lead_data.get("payment_remaining_amount")
            if rem_val is not None and rem_val > 0:
                lead_data["payment_status"] = LeadPaymentStatus.PARTIAL.value
                if lead_data.get("payment_paid_amount") is None:
                    lead_data["payment_paid_amount"] = 0.0
            else:
                lead_data["payment_status"] = LeadPaymentStatus.FULL.value
                lead_data["payment_remaining_amount"] = 0.0
        lead_data["payment_updated_at"] = datetime.now(timezone.utc)

    lead: Optional[Lead] = None
    min_sequence = 1
    for attempt in range(5):
        next_code, assigned_seq = await generate_next_lead_code(
            db,
            system_id,
            min_sequence=min_sequence,
        )
        candidate = Lead(
            lead_code=next_code,
            organization_id=system_id,
            owner_id=target_owner_id,
            created_by_id=current_user.id,
            updated_by_id=current_user.id,
            **lead_data,
        )
        try:
            db.add(candidate)
            await db.flush()
            initial_service_name = _resolve_initial_lead_service_name(
                candidate.service_type,
                candidate.course,
                candidate.service_name,
            )
            if initial_service_name:
                db.add(
                    LeadService(
                        organization_id=system_id,
                        lead_id=candidate.id,
                        service_name=initial_service_name,
                        added_by_id=current_user.id,
                    )
                )
            if target_owner_id != current_user.id:
                lead_label = format_lead_label(candidate)
                await enqueue_notifications(
                    db,
                    system_id=system_id,
                    recipient_user_ids=[target_owner_id],
                    event_type="lead_assigned",
                    title="Lead assigned to you",
                    message=f"{current_user.name} assigned {lead_label} to you.",
                    actor_id=current_user.id,
                    lead_id=candidate.id,
                    lead_code=candidate.lead_code,
                )
            await db.commit()
            await db.refresh(candidate)
            lead = candidate
            break
        except IntegrityError:
            await db.rollback()
            min_sequence = assigned_seq + 1
            if attempt == 4:
                logger.exception("Exhausted lead_code retries in system %s", system_id)
                raise HTTPException(
                    status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                    detail="Failed to assign unique lead ID",
                )
        except Exception:
            await db.rollback()
            logger.exception("Failed to create lead in system %s", system_id)
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to create lead",
            )
    assert lead is not None
    return await _serialize_lead(lead, current_user, membership, db)


@router.get(
    "",
    response_model=LeadListResponse,
    summary="List leads in organization",
)
@router.get(
    "/",
    response_model=LeadListResponse,
    include_in_schema=False,
)
async def list_leads(
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page (max 100)"),
    follow_up_status: Optional[str] = Query(
        "all",
        description="Filter leads by follow-up status: 'upcoming', 'overdue', or 'all' (default: 'all')",
    ),
    start_date: Optional[str] = Query(
        None,
        description="Lower bound for next_follow_up (inclusive, timezone-aware ISO 8601 string)",
    ),
    end_date: Optional[str] = Query(
        None,
        description="Upper bound for next_follow_up (inclusive, timezone-aware ISO 8601 string)",
    ),
    follow_up_from: Optional[str] = Query(
        None,
        description="Alias for start_date",
        include_in_schema=False,
    ),
    follow_up_to: Optional[str] = Query(
        None,
        description="Alias for end_date",
        include_in_schema=False,
    ),
    search: Optional[str] = Query(
        None,
        description="Case-insensitive literal search across contact, academic, and source fields",
    ),
    status: Optional[str] = Query(
        None,
        description="Filter by exact lead status (e.g. 'New Leads', 'Interested')",
    ),
    owner_id: Optional[uuid.UUID] = Query(
        None,
        description="Filter by lead owner UUID",
    ),
    source: Optional[str] = Query(
        None,
        description="Filter by case-insensitive exact source project",
    ),
    source_project: Optional[str] = Query(
        None,
        description="Alias for source",
        include_in_schema=False,
    ),
    course: Optional[str] = Query(
        None,
        description="Filter by case-insensitive exact course",
    ),
    company: Optional[str] = Query(
        None,
        description="Filter by case-insensitive exact company / institute",
    ),
    company_institute: Optional[str] = Query(
        None,
        description="Alias for company",
        include_in_schema=False,
    ),
    sort_by: str = Query(
        "created_at",
        description="Field to sort by ('created_at', 'updated_at', 'first_name', 'last_name', 'next_follow_up', 'status', 'archived_at')",
    ),
    sort_order: str = Query(
        "desc",
        description="Sort direction ('asc' or 'desc')",
    ),
    archived: bool = Query(
        False,
        description="Filter by archive state: false for active leads (default), true for archived leads",
    ),
    is_archived: Optional[bool] = Query(
        None,
        description="Alias for archived",
        include_in_schema=False,
    ),
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> LeadListResponse:
    """List leads visible to the authenticated user in the system.

    - Admins of the system see all leads in the system.
    - Regular members see only leads where they
      are the owner OR have an explicit LeadAccess grant.
    - Excludes archived leads by default (archived=False); returns only archived leads when archived=True.
    - Supports follow-up state filtering:
      * 'upcoming': scheduled at or after current UTC time (and <= end_date if supplied).
      * 'overdue': non-null follow-up time earlier than current UTC time.
      * 'all': all otherwise-visible leads (default).
    - Supports timezone-aware start_date and end_date filtering.
    - Supports case-insensitive multi-field search across 9 fields with SQL wildcard escaping.
    - Supports field filters: status (canonical values), owner_id, source, course, company.
    - Supports sorting by created_at, updated_at, first_name, last_name, next_follow_up, status, and archived_at.
    - next_follow_up and archived_at sort NULLs last in both asc and desc directions.
    - All queries use Lead.id.desc() as a secondary tie-breaker for deterministic pagination.
    """
    now_utc = datetime.now(timezone.utc)

    status_clean = follow_up_status.lower().strip() if follow_up_status else "all"
    if status_clean not in {"all", "upcoming", "overdue"}:
        raise HTTPException(
            status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid follow_up_status. Must be 'upcoming', 'overdue', or 'all'.",
        )

    effective_start = start_date or follow_up_from
    effective_end = end_date or follow_up_to

    start_dt = parse_aware_datetime(effective_start, "start_date")
    end_dt = parse_aware_datetime(effective_end, "end_date")

    if start_dt is not None and end_dt is not None and start_dt > end_dt:
        raise HTTPException(
            status_code=http_status.HTTP_400_BAD_REQUEST,
            detail="start_date cannot be later than end_date.",
        )

    # Validate status against canonical LeadStatus values
    canonical_status: Optional[str] = None
    if status is not None:
        valid_statuses = {s.value for s in LeadStatus}
        if status not in valid_statuses:
            raise HTTPException(
                status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid status '{status}'. Must be one of: {', '.join(sorted(valid_statuses))}.",
            )
        canonical_status = status

    # Validate sort parameters
    sort_by_clean = sort_by.strip().lower() if sort_by else "created_at"
    if sort_by_clean not in SORT_COLUMN_MAP:
        valid_sort_fields = ", ".join(sorted(SORT_COLUMN_MAP.keys()))
        raise HTTPException(
            status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid sort_by field '{sort_by}'. Must be one of: {valid_sort_fields}.",
        )

    sort_order_clean = sort_order.strip().lower() if sort_order else "desc"
    if sort_order_clean not in {"asc", "desc"}:
        raise HTTPException(
            status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Invalid sort_order '{sort_order}'. Must be 'asc' or 'desc'.",
        )

    effective_source = source or source_project
    effective_company = company or company_institute
    effective_archived = is_archived if is_archived is not None else archived

    is_admin = (membership.role == OrgRole.ADMIN.value)
    base_query = build_org_leads_query(
        organization_id=membership.organization_id,
        user_id=current_user.id,
        is_admin=is_admin,
        follow_up_status=status_clean,
        start_date=start_dt,
        end_date=end_dt,
        now_utc=now_utc,
        search=search,
        status=canonical_status,
        owner_id=owner_id,
        source=effective_source,
        course=course,
        company=effective_company,
        archived=effective_archived,
    )

    # Compute total count of matching leads
    count_stmt = select(func.count()).select_from(base_query.subquery())
    total_res = await db.execute(count_stmt)
    total = total_res.scalar_one()

    # Determine sort ordering
    sort_col = SORT_COLUMN_MAP[sort_by_clean]
    if sort_by_clean in {"next_follow_up", "archived_at"}:
        primary_order = sort_col.asc().nulls_last() if sort_order_clean == "asc" else sort_col.desc().nulls_last()
    else:
        primary_order = sort_col.asc() if sort_order_clean == "asc" else sort_col.desc()

    # Deterministic ordering and pagination with secondary tie-breaker
    paged_query = (
        base_query
        .order_by(primary_order, Lead.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    leads_res = await db.execute(paged_query)
    leads = leads_res.scalars().all()

    serialized = await _serialize_leads(list(leads), current_user, membership, db)
    return LeadListResponse(
        items=serialized,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/archived",
    response_model=LeadListResponse,
    summary="List archived leads in organization",
)
@router.get(
    "/archived/",
    response_model=LeadListResponse,
    include_in_schema=False,
)
async def list_archived_leads(
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page (max 100)"),
    follow_up_status: Optional[str] = Query(
        "all",
        description="Filter leads by follow-up status: 'upcoming', 'overdue', or 'all' (default: 'all')",
    ),
    start_date: Optional[str] = Query(
        None,
        description="Lower bound for next_follow_up (inclusive, timezone-aware ISO 8601 string)",
    ),
    end_date: Optional[str] = Query(
        None,
        description="Upper bound for next_follow_up (inclusive, timezone-aware ISO 8601 string)",
    ),
    follow_up_from: Optional[str] = Query(
        None,
        description="Alias for start_date",
        include_in_schema=False,
    ),
    follow_up_to: Optional[str] = Query(
        None,
        description="Alias for end_date",
        include_in_schema=False,
    ),
    search: Optional[str] = Query(
        None,
        description="Case-insensitive literal search across contact, academic, and source fields",
    ),
    status: Optional[str] = Query(
        None,
        description="Filter by exact lead status (e.g. 'New Leads', 'Interested')",
    ),
    owner_id: Optional[uuid.UUID] = Query(
        None,
        description="Filter by lead owner UUID",
    ),
    source: Optional[str] = Query(
        None,
        description="Filter by case-insensitive exact source project",
    ),
    source_project: Optional[str] = Query(
        None,
        description="Alias for source",
        include_in_schema=False,
    ),
    course: Optional[str] = Query(
        None,
        description="Filter by case-insensitive exact course",
    ),
    company: Optional[str] = Query(
        None,
        description="Filter by case-insensitive exact company / institute",
    ),
    company_institute: Optional[str] = Query(
        None,
        description="Alias for company",
        include_in_schema=False,
    ),
    sort_by: str = Query(
        "created_at",
        description="Field to sort by ('created_at', 'updated_at', 'first_name', 'last_name', 'next_follow_up', 'status', 'archived_at')",
    ),
    sort_order: str = Query(
        "desc",
        description="Sort direction ('asc' or 'desc')",
    ),
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> LeadListResponse:
    """Convenience endpoint to list archived leads in the system."""
    return await list_leads(
        page=page,
        page_size=page_size,
        follow_up_status=follow_up_status,
        start_date=start_date,
        end_date=end_date,
        follow_up_from=follow_up_from,
        follow_up_to=follow_up_to,
        search=search,
        status=status,
        owner_id=owner_id,
        source=source,
        source_project=source_project,
        course=course,
        company=company,
        company_institute=company_institute,
        sort_by=sort_by,
        sort_order=sort_order,
        archived=True,
        is_archived=None,
        current_user=current_user,
        membership=membership,
        db=db,
    )


@router.get(
    "/service-types",
    response_model=List[str],
    summary="List distinct service types used across visible leads",
)
@router.get(
    "/service-types/",
    response_model=List[str],
    include_in_schema=False,
)
async def list_service_types(
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> List[str]:
    """Return distinct non-empty service types recorded on visible leads and lead_services."""
    system_id = membership.organization_id
    lead_stmt = (
        select(Lead.service_type)
        .where(
            Lead.organization_id == system_id,
            Lead.service_type.is_not(None),
            func.length(func.trim(Lead.service_type)) > 0,
            Lead.service_type.notin_(("Training", "Corporate")),
        )
        .distinct()
    )
    service_name_stmt = (
        select(Lead.service_name)
        .where(
            Lead.organization_id == system_id,
            Lead.service_name.is_not(None),
            func.length(func.trim(Lead.service_name)) > 0,
        )
        .distinct()
    )
    svc_stmt = (
        select(LeadService.service_name)
        .join(Lead, LeadService.lead_id == Lead.id)
        .where(
            LeadService.organization_id == system_id,
            func.length(func.trim(LeadService.service_name)) > 0,
        )
        .distinct()
    )
    if membership.role != OrgRole.ADMIN.value:
        shared_subquery = select(LeadAccess.lead_id).where(LeadAccess.user_id == current_user.id)
        visibility = or_(Lead.owner_id == current_user.id, Lead.id.in_(shared_subquery))
        lead_stmt = lead_stmt.where(visibility)
        service_name_stmt = service_name_stmt.where(visibility)
        svc_stmt = svc_stmt.where(visibility)

    res1 = await db.execute(lead_stmt)
    res_svc_names = await db.execute(service_name_stmt)
    res2 = await db.execute(svc_stmt)
    deduped: Dict[str, str] = {}
    for raw in (
        list(res1.scalars().all())
        + list(res_svc_names.scalars().all())
        + list(res2.scalars().all())
    ):
        cleaned = raw.strip() if raw else ""
        if cleaned:
            deduped.setdefault(cleaned.lower(), cleaned)
    return sorted(deduped.values(), key=lambda s: s.lower())


@router.get(
    "/courses",
    response_model=List[str],
    summary="List shared Training courses in the system catalogue",
)
@router.get(
    "/courses/",
    response_model=List[str],
    include_in_schema=False,
)
async def list_courses(
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> List[str]:
    """Return all shared courses in the system catalogue (seeded once, never hitting external hosts)."""
    system_id = membership.organization_id
    seeded = await ensure_system_courses_seeded(db, system_id=system_id)
    if seeded:
        await db.commit()

    res = await db.execute(
        select(Course.name)
        .where(Course.organization_id == system_id)
    )
    return sorted(res.scalars().all(), key=lambda s: s.lower())


@router.get(
    "/sources",
    response_model=List[str],
    summary="List distinct lead sources recorded across visible leads",
)
@router.get(
    "/sources/",
    response_model=List[str],
    include_in_schema=False,
)
async def list_sources(
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> List[str]:
    """Return distinct non-empty source_project values across visible leads."""
    system_id = membership.organization_id
    stmt = (
        select(Lead.source_project)
        .where(
            Lead.organization_id == system_id,
            Lead.source_project.is_not(None),
            func.length(func.trim(Lead.source_project)) > 0,
        )
        .distinct()
    )
    if membership.role != OrgRole.ADMIN.value:
        shared_subquery = select(LeadAccess.lead_id).where(LeadAccess.user_id == current_user.id)
        stmt = stmt.where(or_(Lead.owner_id == current_user.id, Lead.id.in_(shared_subquery)))

    res = await db.execute(stmt)
    deduped: Dict[str, str] = {}
    for raw in res.scalars().all():
        cleaned = raw.strip() if raw else ""
        if cleaned:
            deduped.setdefault(cleaned.lower(), cleaned)
    return sorted(deduped.values(), key=lambda s: s.lower())


@router.post(
    "/courses",
    response_model=CourseItemResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Add a course to the shared system catalogue (Admin only)",
)
@router.post(
    "/courses/",
    response_model=CourseItemResponse,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
async def add_course_to_catalog(
    body: CourseCreateRequest,
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> CourseItemResponse:
    """Allow a system admin to add a unique course to the shared system catalogue."""
    if membership.role != OrgRole.ADMIN.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admins of the system can add new courses",
        )

    system_id = membership.organization_id
    await ensure_system_courses_seeded(db, system_id=system_id)

    display_name, norm_key = normalize_course_name(body.name)
    existing = (
        await db.execute(
            select(Course).where(
                Course.organization_id == system_id,
                Course.normalized_name == norm_key,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Course '{existing.name}' already exists in the shared catalogue",
        )

    course = Course(
        organization_id=system_id,
        name=display_name,
        normalized_name=norm_key,
        created_by_id=current_user.id,
        created_at=datetime.now(timezone.utc),
    )
    db.add(course)
    try:
        await db.commit()
        await db.refresh(course)
    except IntegrityError:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Course '{display_name}' already exists in the shared catalogue",
        )
    except Exception:
        await db.rollback()
        logger.exception("Failed to add course '%s' in system %s", display_name, system_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to save course",
        )

    return CourseItemResponse.model_validate(course)


@router.get(
    "/bulk-import/template",
    summary="Download Bulk Add Leads Excel template (Admin only)",
)
@router.get(
    "/bulk-import/template/",
    include_in_schema=False,
)
async def download_bulk_leads_template(
    admin_membership: OrganizationMembership = Depends(require_system_admin),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Generate and return the latest aligned .xlsx Bulk Add Leads template."""
    xlsx_bytes = await build_bulk_leads_template_bytes(
        db,
        system_id=admin_membership.organization_id,
    )
    return Response(
        content=xlsx_bytes,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="trackedge-bulk-add-leads-template.xlsx"'
        },
    )


@router.get(
    "/bulk-import/users",
    response_model=List[BulkActiveUserOption],
    summary="List active users eligible for bulk assignment and sharing (Admin only)",
)
@router.get(
    "/bulk-import/users/",
    response_model=List[BulkActiveUserOption],
    include_in_schema=False,
)
async def list_bulk_import_active_users(
    admin_membership: OrganizationMembership = Depends(require_system_admin),
    db: AsyncSession = Depends(get_db),
) -> List[BulkActiveUserOption]:
    """Return active system users with email and role for the bulk assignment window."""
    stmt = (
        select(User, OrganizationMembership)
        .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
        .where(
            OrganizationMembership.organization_id == admin_membership.organization_id,
            OrganizationMembership.status == MembershipStatus.ACTIVE.value,
            User.is_active.is_(True),
        )
        .order_by(func.lower(User.name).asc(), User.id.asc())
    )
    rows = (await db.execute(stmt)).all()
    return [
        BulkActiveUserOption(
            user_id=user.id,
            name=user.name,
            email=user.email,
            role="ADMIN" if membership.role == OrgRole.ADMIN.value else "MEMBER",
        )
        for user, membership in rows
    ]


@router.post(
    "/bulk-import/preview",
    response_model=BulkImportPreviewResponse,
    summary="Validate an uploaded Bulk Add Leads Excel file before import (Admin only)",
)
@router.post(
    "/bulk-import/preview/",
    response_model=BulkImportPreviewResponse,
    include_in_schema=False,
)
async def preview_bulk_import(
    file: UploadFile = File(...),
    admin_membership: OrganizationMembership = Depends(require_system_admin),
    db: AsyncSession = Depends(get_db),
) -> BulkImportPreviewResponse:
    """Inspect an uploaded .xlsx workbook and return row-level validation diagnostics."""
    filename = (file.filename or "upload.xlsx").strip()
    if not filename.lower().endswith(".xlsx"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Please upload an Excel workbook with a .xlsx extension.",
        )

    raw_bytes = await file.read(5 * 1024 * 1024 + 1)
    if len(raw_bytes) > 5 * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Workbook exceeds the 5 MB upload limit.",
        )

    try:
        return await preview_bulk_leads_workbook(
            db,
            system_id=admin_membership.organization_id,
            filename=filename,
            file_bytes=raw_bytes,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post(
    "/bulk-import/commit",
    response_model=BulkImportCommitResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Atomically import validated leads with ownership and access grants (Admin only)",
)
@router.post(
    "/bulk-import/commit/",
    response_model=BulkImportCommitResponse,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
async def commit_bulk_import(
    body: BulkImportCommitRequest,
    current_user: User = Depends(get_current_user),
    admin_membership: OrganizationMembership = Depends(require_system_admin),
    db: AsyncSession = Depends(get_db),
) -> BulkImportCommitResponse:
    """Create reviewed leads, services, ownerships, shared grants, activities, and notifications."""
    try:
        return await commit_bulk_leads(
            db,
            system_id=admin_membership.organization_id,
            actor=current_user,
            payload=body,
        )
    except ValueError as exc:
        await db.rollback()
        msg = str(exc)
        status_code = (
            status.HTTP_409_CONFLICT
            if "duplicate" in msg.lower()
            else status.HTTP_422_UNPROCESSABLE_CONTENT
        )
        raise HTTPException(status_code=status_code, detail=msg) from exc
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Duplicate or conflicting lead data prevented bulk import. No leads were created.",
        ) from exc
    except Exception as exc:
        await db.rollback()
        logger.exception("Bulk lead import commit failed in system %s", admin_membership.organization_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to import leads.",
        ) from exc


@router.get(
    "/export/meta",
    response_model=ExportMetadataResponse,
    summary="Get admin export filter counts, owners, and selectable fields (Admin only)",
)
@router.get(
    "/export/meta/",
    response_model=ExportMetadataResponse,
    include_in_schema=False,
)
async def get_leads_export_metadata(
    status_filter: Optional[LeadStatus] = Query(None, alias="status"),
    owner_id: Optional[uuid.UUID] = Query(None),
    include_archived: bool = Query(False),
    admin_membership: OrganizationMembership = Depends(require_system_admin),
    db: AsyncSession = Depends(get_db),
) -> ExportMetadataResponse:
    """Return matching lead count, active filter summary, owners, and available export fields."""
    try:
        return await get_export_metadata(
            db,
            system_id=admin_membership.organization_id,
            status_filter=status_filter,
            owner_id=owner_id,
            include_archived=include_archived,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc


@router.post(
    "/export",
    summary="Export filtered system lead data as CSV, Excel, JSON, or PDF (Admin only)",
)
@router.post(
    "/export/",
    include_in_schema=False,
)
async def export_leads_data(
    body: LeadExportRequest,
    current_user: User = Depends(get_current_user),
    admin_membership: OrganizationMembership = Depends(require_system_admin),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Generate and return a filtered admin lead export in the requested format."""
    try:
        file_bytes, media_type, filename = await generate_leads_export(
            db,
            system_id=admin_membership.organization_id,
            actor=current_user,
            request=body,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except Exception as exc:
        logger.exception("Lead export failed in system %s", admin_membership.organization_id)
        raise HTTPException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to generate lead export.",
        ) from exc

    return Response(
        content=file_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Export-Filename": filename,
        },
    )


@router.get(
    "/universal-search",
    response_model=UniversalLeadSearchResponse,
    summary="Organization-wide universal lead lookup by phone, email, or Lead ID",
)
@router.get(
    "/universal-search/",
    response_model=UniversalLeadSearchResponse,
    include_in_schema=False,
)
async def universal_search_leads(
    q: str = Query(..., min_length=1, max_length=255, description="Phone (5+ digits), Email (with @), or Lead ID"),
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> UniversalLeadSearchResponse:
    """Search across all leads in the system by phone, email, or Lead ID.

    Enforces strict field-level isolation on responses:
    - Phone search returns name, lead_code, owner_name, and the matched phone only (never email).
    - Email search returns name, lead_code, owner_name, and email only (never phone).
    - Lead ID search returns name, lead_code, and owner_name only (never phone or email).
    """
    term = q.strip()
    query_type = _classify_universal_query(term)
    if query_type is None:
        return UniversalLeadSearchResponse(items=[], query_type=None, too_broad=True)

    stmt = select(Lead).where(Lead.organization_id == membership.organization_id)

    if query_type == "email":
        escaped = escape_like_term(term)
        stmt = stmt.where(Lead.email.ilike(f"%{escaped}%", escape="\\"))
    elif query_type == "phone":
        digits = _digits_only(term)
        escaped_digits = escape_like_term(digits)
        stmt = stmt.where(
            or_(
                _normalized_phone_expr(Lead.phone_1).ilike(f"%{escaped_digits}%", escape="\\"),
                _normalized_phone_expr(Lead.phone_2).ilike(f"%{escaped_digits}%", escape="\\"),
            )
        )
    else:
        parsed_uuid: Optional[uuid.UUID] = None
        try:
            parsed_uuid = uuid.UUID(term)
        except ValueError:
            parsed_uuid = None
        if parsed_uuid is not None:
            stmt = stmt.where(Lead.id == parsed_uuid)
        else:
            stmt = stmt.where(func.upper(Lead.lead_code) == term.upper())

    stmt = stmt.order_by(Lead.updated_at.desc(), Lead.id.desc()).limit(10)
    leads = (await db.execute(stmt)).scalars().all()
    if not leads:
        return UniversalLeadSearchResponse(items=[], query_type=query_type, too_broad=False)

    is_admin = (membership.role == OrgRole.ADMIN.value)
    shared_ids = set()
    if not is_admin:
        non_owned = [lead.id for lead in leads if lead.owner_id != current_user.id]
        if non_owned:
            acc_res = await db.execute(
                select(LeadAccess.lead_id).where(
                    LeadAccess.user_id == current_user.id,
                    LeadAccess.lead_id.in_(non_owned),
                )
            )
            shared_ids = set(acc_res.scalars().all())

    owner_ids = {lead.owner_id for lead in leads if lead.owner_id}
    owner_name_map: Dict[uuid.UUID, str] = {}
    if owner_ids:
        owner_rows = (
            await db.execute(select(User.id, User.name).where(User.id.in_(owner_ids)))
        ).all()
        owner_name_map = {row.id: row.name for row in owner_rows}

    results: List[UniversalLeadSearchItem] = []
    search_digits = _digits_only(term) if query_type == "phone" else ""
    for lead in leads:
        full_name = f"{lead.first_name} {lead.last_name}".strip() if lead.last_name else lead.first_name
        has_access = is_admin or lead.owner_id == current_user.id or lead.id in shared_ids

        matched_value: Optional[str] = None
        if query_type == "phone":
            if search_digits and search_digits in _digits_only(lead.phone_1):
                matched_value = lead.phone_1
            elif lead.phone_2 and search_digits and search_digits in _digits_only(lead.phone_2):
                matched_value = lead.phone_2
            else:
                matched_value = lead.phone_1
        elif query_type == "email":
            matched_value = lead.email

        results.append(
            UniversalLeadSearchItem(
                id=lead.id,
                lead_code=lead.lead_code,
                full_name=full_name,
                owner_name=owner_name_map.get(lead.owner_id),
                matched_field=query_type,
                matched_value=matched_value,
                is_archived=(lead.archived_at is not None),
                has_access=has_access,
            )
        )

    return UniversalLeadSearchResponse(items=results, query_type=query_type, too_broad=False)


# ---------------------------------------------------------------------------
# Phase 4.3 Endpoints: Individual Lead Retrieval & Partial Update
# ---------------------------------------------------------------------------

@router.get(
    "/{lead_id}",
    response_model=LeadResponse,
    summary="Retrieve individual lead",
)
@router.get(
    "/{lead_id}/",
    response_model=LeadResponse,
    include_in_schema=False,
)
async def get_lead(
    lead: Lead = Depends(require_lead_view),
    current_user: User = Depends(get_current_user),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    db: AsyncSession = Depends(get_db),
) -> LeadResponse:
    """Retrieve an individual lead by ID."""
    return await _serialize_lead(lead, current_user, membership, db)


@router.patch(
    "/{lead_id}",
    response_model=LeadResponse,
    summary="Partially update individual lead",
)
@router.patch(
    "/{lead_id}/",
    response_model=LeadResponse,
    include_in_schema=False,
)
async def update_lead(
    body: LeadUpdate,
    lead: Lead = Depends(require_lead_edit),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadResponse:
    """Partially update an individual lead by ID.

    Requires EDIT permission (System Admin, Lead Owner, or explicit EDIT grant).
    VIEW-only users receive HTTP 403 Forbidden.
    Empty payloads receive HTTP 400 Bad Request.

    Mobile Number Protection:
    Only admins of the system are permitted to update or clear phone_1 or phone_2.
    """
    update_data = body.model_dump(exclude_unset=True)
    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Update payload cannot be empty",
        )

    # Mobile Number Protection: Non-admins cannot submit phone_1 or phone_2
    is_admin = (membership.role == OrgRole.ADMIN.value)
    if not is_admin and ("phone_1" in update_data or "phone_2" in update_data):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admins of the system are permitted to update mobile number fields",
        )

    payment_field_names = ("payment_status", "payment_paid_amount", "payment_remaining_amount")
    has_payment_update = any(name in update_data for name in payment_field_names)
    if not is_admin and has_payment_update:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only admins of the system are permitted to update payment details",
        )

    lead_id = lead.id

    # Detect genuine status change before mutating lead attributes
    old_status = lead.status
    status_changed = False
    new_status_val: Optional[str] = None
    if "status" in update_data:
        new_status_val = update_data["status"]
        if isinstance(new_status_val, enum.Enum):
            new_status_val = new_status_val.value
        if new_status_val != old_status:
            status_changed = True

    if not is_admin and old_status == LeadStatus.ENROLLED.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Enrolled leads are locked. Only admins of the system can edit or change the status of an enrolled lead.",
        )

    if (
        is_admin
        and status_changed
        and new_status_val == LeadStatus.ENROLLED.value
        and update_data.get("payment_status") is None
        and lead.payment_status is None
    ):
        raise HTTPException(
            status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Specify whether payment is 100% complete or has an amount remaining when enrolling a lead.",
        )

    payment_updated = False
    if is_admin and has_payment_update:
        raw_p_status = update_data.get("payment_status", lead.payment_status)
        if isinstance(raw_p_status, enum.Enum):
            raw_p_status = raw_p_status.value
        eff_paid = (
            update_data["payment_paid_amount"]
            if "payment_paid_amount" in update_data
            else lead.payment_paid_amount
        )
        eff_rem = (
            update_data["payment_remaining_amount"]
            if "payment_remaining_amount" in update_data
            else lead.payment_remaining_amount
        )
        if raw_p_status is None:
            raw_p_status = (
                LeadPaymentStatus.PARTIAL.value
                if (eff_rem is not None and float(eff_rem) > 0)
                else LeadPaymentStatus.FULL.value
            )
        if raw_p_status == LeadPaymentStatus.FULL.value:
            if "payment_remaining_amount" in update_data and eff_rem is not None and float(eff_rem) > 0:
                raise HTTPException(
                    status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Remaining amount must be 0 when payment is 100% complete.",
                )
            update_data["payment_status"] = LeadPaymentStatus.FULL.value
            update_data["payment_remaining_amount"] = 0.0
        elif raw_p_status == LeadPaymentStatus.PARTIAL.value:
            if eff_rem is None or float(eff_rem) <= 0:
                raise HTTPException(
                    status_code=http_status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail="Remaining amount must be greater than 0 when payment has an amount left.",
                )
            if eff_paid is None:
                update_data["payment_paid_amount"] = 0.0
            update_data["payment_status"] = LeadPaymentStatus.PARTIAL.value
        payment_updated = True

    eff_service_type = update_data.get("service_type", lead.service_type)
    if isinstance(eff_service_type, enum.Enum):
        eff_service_type = eff_service_type.value
    if eff_service_type == "Training" and "course" in update_data and update_data["course"]:
        update_data["course"] = await _validate_training_course_selection(
            db,
            system_id=lead.organization_id,
            is_admin=is_admin,
            course_value=update_data["course"],
            existing_course=lead.course,
        )

    for field, value in update_data.items():
        if isinstance(value, enum.Enum):
            setattr(lead, field, value.value)
        else:
            setattr(lead, field, value)

    if payment_updated:
        lead.payment_updated_at = datetime.now(timezone.utc)

    lead.updated_by_id = current_user.id
    lead.updated_at = datetime.now(timezone.utc)

    if any(field in update_data for field in ("service_type", "course", "service_name")):
        svc_clean = _resolve_initial_lead_service_name(
            lead.service_type,
            lead.course,
            lead.service_name,
        )
        if svc_clean:
            existing_svc = (
                await db.execute(
                    select(LeadService.id).where(
                        LeadService.lead_id == lead_id,
                        func.lower(LeadService.service_name) == svc_clean.lower(),
                    )
                )
            ).scalar_one_or_none()
            if existing_svc is None:
                db.add(
                    LeadService(
                        organization_id=lead.organization_id,
                        lead_id=lead_id,
                        service_name=svc_clean,
                        added_by_id=current_user.id,
                    )
                )

    if status_changed and new_status_val is not None:
        activity = LeadActivity(
            lead_id=lead_id,
            actor_id=current_user.id,
            activity_type="lead_status_changed",
            description=f"Status changed from '{old_status}' to '{new_status_val}'",
            activity_metadata={
                "previous_status": old_status,
                "new_status": new_status_val,
                "old_status": old_status,
            },
        )
        db.add(activity)

    if payment_updated:
        paid_val = lead.payment_paid_amount
        rem_val = lead.payment_remaining_amount or 0.0
        if lead.payment_status == LeadPaymentStatus.FULL.value:
            desc = (
                f"Payment recorded: 100% complete (Paid: {paid_val:g})"
                if paid_val is not None
                else "Payment recorded: 100% complete"
            )
        else:
            desc = (
                f"Payment recorded: Paid {paid_val or 0:g}, Remaining {rem_val:g}"
            )
        db.add(
            LeadActivity(
                lead_id=lead_id,
                actor_id=current_user.id,
                activity_type="lead_payment_updated",
                description=desc,
                activity_metadata={
                    "payment_status": lead.payment_status,
                    "payment_paid_amount": paid_val,
                    "payment_remaining_amount": rem_val,
                },
            )
        )

    if status_changed and new_status_val is not None:
        recipients = await get_lead_notification_recipients(
            db,
            lead,
            exclude_user_id=current_user.id,
        )
        if recipients:
            lead_label = format_lead_label(lead)
            await enqueue_notifications(
                db,
                system_id=lead.organization_id,
                recipient_user_ids=recipients,
                event_type="lead_status_changed",
                title=f"Lead moved to {new_status_val}",
                message=f"{current_user.name} changed {lead_label} from '{old_status}' to '{new_status_val}'.",
                actor_id=current_user.id,
                lead_id=lead.id,
                lead_code=lead.lead_code,
            )

    try:
        await db.commit()
        await db.refresh(lead)
    except Exception:
        await db.rollback()
        logger.exception("Failed to update lead %s", lead_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to update lead",
        )

    return await _serialize_lead(lead, current_user, membership, db)


# ---------------------------------------------------------------------------
# Phase 5 Endpoints: Lead Sharing & Ownership Transfer
# ---------------------------------------------------------------------------

@router.get(
    "/{lead_id}/access",
    response_model=List[LeadAccessItemResponse],
    summary="List explicit lead access grants",
)
@router.get(
    "/{lead_id}/access/",
    response_model=List[LeadAccessItemResponse],
    include_in_schema=False,
)
async def list_lead_access(
    lead: Lead = Depends(require_lead_owner_or_admin),
    db: AsyncSession = Depends(get_db),
) -> List[LeadAccessItemResponse]:
    """List all explicit access grants for a lead."""
    stmt = (
        select(LeadAccess, User.name, User.email)
        .join(User, LeadAccess.user_id == User.id)
        .join(
            OrganizationMembership,
            (OrganizationMembership.user_id == User.id)
            & (OrganizationMembership.organization_id == lead.organization_id)
            & (OrganizationMembership.status == MembershipStatus.ACTIVE.value),
        )
        .where(
            LeadAccess.lead_id == lead.id,
            LeadAccess.user_id != lead.owner_id,
            User.is_active.is_(True),
        )
        .order_by(LeadAccess.created_at.asc(), LeadAccess.user_id.asc())
    )
    res = await db.execute(stmt)
    rows = res.all()

    return [
        LeadAccessItemResponse(
            id=access.id,
            lead_id=access.lead_id,
            user_id=access.user_id,
            name=user_name,
            email=user_email,
            permission=access.permission,
            granted_at=access.created_at,
            granted_by_id=access.granted_by_id,
        )
        for access, user_name, user_email in rows
    ]


@router.put(
    "/{lead_id}/access/{user_id}",
    response_model=LeadAccessItemResponse,
    summary="Grant or update explicit lead access",
)
@router.put(
    "/{lead_id}/access/{user_id}/",
    response_model=LeadAccessItemResponse,
    include_in_schema=False,
)
async def grant_or_update_lead_access(
    user_id: uuid.UUID,
    body: LeadAccessGrantRequest,
    lead: Lead = Depends(require_lead_owner_or_admin),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadAccessItemResponse:
    """Grant or update explicit access for a user on a lead (idempotent upsert)."""
    if user_id == lead.owner_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot grant explicit access to the lead owner",
        )

    target_mem_stmt = (
        select(OrganizationMembership, User)
        .join(User, OrganizationMembership.user_id == User.id)
        .where(
            OrganizationMembership.organization_id == lead.organization_id,
            OrganizationMembership.user_id == user_id,
            OrganizationMembership.status == MembershipStatus.ACTIVE.value,
            User.is_active.is_(True),
        )
    )
    target_res = await db.execute(target_mem_stmt)
    target_row = target_res.first()
    if target_row is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Recipient must be an active user in the system",
        )
    _, recipient_user = target_row
    recipient_name = recipient_user.name
    recipient_email = recipient_user.email
    lead_id = lead.id

    # Check for existing grant
    existing_stmt = select(LeadAccess).where(
        LeadAccess.lead_id == lead_id,
        LeadAccess.user_id == user_id,
    )
    existing_res = await db.execute(existing_stmt)
    existing_access: LeadAccess | None = existing_res.scalar_one_or_none()

    requested_permission = body.permission.value
    activity_to_log: Optional[LeadActivity] = None

    if existing_access is not None:
        if existing_access.permission == requested_permission:
            # Idempotent: No change needed, do not emit duplicate activity event
            return LeadAccessItemResponse(
                id=existing_access.id,
                lead_id=existing_access.lead_id,
                user_id=existing_access.user_id,
                name=recipient_name,
                email=recipient_email,
                permission=existing_access.permission,
                granted_at=existing_access.created_at,
                granted_by_id=existing_access.granted_by_id,
            )

        old_perm = existing_access.permission
        existing_access.permission = requested_permission
        existing_access.granted_by_id = current_user.id
        access_obj = existing_access

        activity_to_log = LeadActivity(
            lead_id=lead_id,
            actor_id=current_user.id,
            activity_type="lead_access_updated",
            description=f"Updated access for {recipient_email} from {old_perm} to {requested_permission}",
            activity_metadata={
                "user_id": str(user_id),
                "old_permission": old_perm,
                "permission": requested_permission,
            },
        )
    else:
        access_obj = LeadAccess(
            lead_id=lead_id,
            user_id=user_id,
            permission=requested_permission,
            granted_by_id=current_user.id,
        )
        db.add(access_obj)

        activity_to_log = LeadActivity(
            lead_id=lead_id,
            actor_id=current_user.id,
            activity_type="lead_shared",
            description=f"Granted {requested_permission} access to {recipient_email}",
            activity_metadata={
                "user_id": str(user_id),
                "permission": requested_permission,
            },
        )

    if activity_to_log is not None:
        db.add(activity_to_log)
        if user_id != current_user.id:
            lead_label = format_lead_label(lead)
            if existing_access is not None:
                notif_type = "lead_access_updated"
                notif_title = "Shared lead permission updated"
                notif_msg = f"{current_user.name} updated your access on {lead_label} to {requested_permission}."
            else:
                notif_type = "lead_shared"
                notif_title = "Lead shared with you"
                notif_msg = f"{current_user.name} shared {lead_label} with you ({requested_permission} access)."
            await enqueue_notifications(
                db,
                system_id=lead.organization_id,
                recipient_user_ids=[user_id],
                event_type=notif_type,
                title=notif_title,
                message=notif_msg,
                actor_id=current_user.id,
                lead_id=lead.id,
                lead_code=lead.lead_code,
            )

    try:
        await db.commit()
        await db.refresh(access_obj)
    except IntegrityError:
        # Roll back the failed transaction before performing additional database queries.
        await db.rollback()

        # Re-read the access record after rollback to inspect concurrent state.
        conflict_stmt = select(LeadAccess).where(
            LeadAccess.lead_id == lead_id,
            LeadAccess.user_id == user_id,
        )
        conflict_res = await db.execute(conflict_stmt)
        concurrent_access: LeadAccess | None = conflict_res.scalar_one_or_none()

        if concurrent_access is not None:
            # If the concurrent request created a record with the requested permission,
            # return the existing record successfully without generating another activity event.
            if concurrent_access.permission == requested_permission:
                return LeadAccessItemResponse(
                    id=concurrent_access.id,
                    lead_id=concurrent_access.lead_id,
                    user_id=concurrent_access.user_id,
                    name=recipient_name,
                    email=recipient_email,
                    permission=concurrent_access.permission,
                    granted_at=concurrent_access.created_at,
                    granted_by_id=concurrent_access.granted_by_id,
                )

            # If the concurrent record has a different permission, resolve the conflict with HTTP 409.
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Concurrent modification conflict: lead access already exists with permission '{concurrent_access.permission}'",
            )

        # If no matching access record exists, preserve safe error handling and do not expose database details.
        logger.exception(
            "IntegrityError during access grant for lead %s user %s with no existing record found",
            lead_id,
            user_id,
        )
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to grant or update lead access",
        )
    except Exception:
        await db.rollback()
        logger.exception("Failed to grant or update lead access for lead %s user %s", lead_id, user_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to grant or update lead access",
        )

    return LeadAccessItemResponse(
        id=access_obj.id,
        lead_id=access_obj.lead_id,
        user_id=access_obj.user_id,
        name=recipient_name,
        email=recipient_email,
        permission=access_obj.permission,
        granted_at=access_obj.created_at,
        granted_by_id=access_obj.granted_by_id,
    )


@router.delete(
    "/{lead_id}/access/{user_id}",
    response_model=LeadAccessRevokeResponse,
    summary="Revoke explicit lead access",
)
@router.delete(
    "/{lead_id}/access/{user_id}/",
    response_model=LeadAccessRevokeResponse,
    include_in_schema=False,
)
async def revoke_lead_access(
    user_id: uuid.UUID,
    lead: Lead = Depends(require_lead_owner_or_admin),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadAccessRevokeResponse:
    """Revoke explicit lead access from a user.

    Only the lead owner or an admin of the system can revoke access.
    Deletes only the LeadAccess record.
    Returns HTTP 404 if no grant exists.
    """
    stmt = select(LeadAccess).where(
        LeadAccess.lead_id == lead.id,
        LeadAccess.user_id == user_id,
    )
    res = await db.execute(stmt)
    access = res.scalar_one_or_none()
    if access is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Access grant not found",
        )

    revoked_permission = access.permission
    await db.delete(access)

    activity = LeadActivity(
        lead_id=lead.id,
        actor_id=current_user.id,
        activity_type="lead_access_revoked",
        description=f"Revoked {revoked_permission} access from user {user_id}",
        activity_metadata={
            "user_id": str(user_id),
            "revoked_permission": revoked_permission,
        },
    )
    db.add(activity)

    try:
        await db.commit()
    except Exception:
        await db.rollback()
        logger.exception("Failed to revoke lead access for lead %s user %s", lead.id, user_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to revoke lead access",
        )

    return LeadAccessRevokeResponse(
        message="Access grant revoked successfully",
        lead_id=lead.id,
        user_id=user_id,
    )


@router.patch(
    "/{lead_id}/owner",
    response_model=LeadResponse,
    summary="Transfer lead ownership",
)
@router.patch(
    "/{lead_id}/owner/",
    response_model=LeadResponse,
    include_in_schema=False,
)
async def transfer_lead_ownership(
    body: LeadOwnerTransferRequest,
    lead: Lead = Depends(require_lead_owner_or_admin),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadResponse:
    """Transfer ownership of a lead to another active user in the system."""
    if membership.role != OrgRole.ADMIN.value and lead.status == LeadStatus.ENROLLED.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Enrolled leads are locked. Only admins of the system can transfer an enrolled lead.",
        )

    target_mem_stmt = (
        select(OrganizationMembership, User)
        .join(User, OrganizationMembership.user_id == User.id)
        .where(
            OrganizationMembership.organization_id == lead.organization_id,
            OrganizationMembership.user_id == body.new_owner_id,
            OrganizationMembership.status == MembershipStatus.ACTIVE.value,
            User.is_active.is_(True),
        )
    )
    target_res = await db.execute(target_mem_stmt)
    target_row = target_res.first()
    if target_row is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New owner must be an active user in the system",
        )
    _, new_owner_user = target_row

    # Idempotent transfer: If already the current owner, do nothing and return
    if lead.owner_id == body.new_owner_id:
        return await _serialize_lead(lead, current_user, membership, db)

    old_owner_id = lead.owner_id
    lead.owner_id = body.new_owner_id
    lead.updated_by_id = current_user.id
    lead.updated_at = datetime.now(timezone.utc)

    # Remove any existing explicit grant for the new owner (prevent redundant self-access)
    del_stmt = delete(LeadAccess).where(
        LeadAccess.lead_id == lead.id,
        LeadAccess.user_id == body.new_owner_id,
    )
    await db.execute(del_stmt)

    activity = LeadActivity(
        lead_id=lead.id,
        actor_id=current_user.id,
        activity_type="lead_owner_transferred",
        description=f"Lead ownership transferred from user {old_owner_id} to user {body.new_owner_id}",
        activity_metadata={
            "old_owner_id": str(old_owner_id),
            "new_owner_id": str(body.new_owner_id),
        },
    )
    db.add(activity)

    if body.new_owner_id != current_user.id:
        lead_label = format_lead_label(lead)
        await enqueue_notifications(
            db,
            system_id=lead.organization_id,
            recipient_user_ids=[body.new_owner_id],
            event_type="lead_assigned",
            title="Lead ownership transferred to you",
            message=f"{current_user.name} transferred ownership of {lead_label} to you.",
            actor_id=current_user.id,
            lead_id=lead.id,
            lead_code=lead.lead_code,
        )

    try:
        await db.commit()
        await db.refresh(lead)
    except Exception:
        await db.rollback()
        logger.exception("Failed to transfer lead ownership for lead %s", lead.id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to transfer lead ownership",
        )

    return await _serialize_lead(lead, current_user, membership, db)


# ---------------------------------------------------------------------------
# Phase 6.4 Endpoints: Lead Archiving and Restoration
# ---------------------------------------------------------------------------

@router.post(
    "/{lead_id}/archive",
    response_model=LeadResponse,
    summary="Archive an individual lead",
)
@router.post(
    "/{lead_id}/archive/",
    response_model=LeadResponse,
    include_in_schema=False,
)
@router.patch(
    "/{lead_id}/archive",
    response_model=LeadResponse,
    include_in_schema=False,
)
@router.patch(
    "/{lead_id}/archive/",
    response_model=LeadResponse,
    include_in_schema=False,
)
async def archive_lead(
    lead: Lead = Depends(require_lead_owner_or_admin),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadResponse:
    """Archive an active lead within the system.

    - Only an admin of the system (ADMIN) or the lead's owner may archive that lead.
    - Shared EDIT or VIEW permissions are explicitly NOT sufficient.
    - Idempotent: Archiving an already archived lead returns the current lead state without duplicate activity logs.
    - Preserves all lead attributes, owner_id, and LeadAccess sharing grants.
    - Transactionally logs a 'lead_archived' activity event.
    """
    if membership.role != OrgRole.ADMIN.value and lead.status == LeadStatus.ENROLLED.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Enrolled leads are locked. Only admins of the system can archive an enrolled lead.",
        )

    if lead.archived_at is not None:
        # Already archived; idempotent return without duplicate activity log
        return await _serialize_lead(lead, current_user, membership, db)

    now = datetime.now(timezone.utc)
    lead_id = lead.id

    lead.archived_at = now
    lead.updated_by_id = current_user.id
    lead.updated_at = now

    activity = LeadActivity(
        lead_id=lead_id,
        actor_id=current_user.id,
        activity_type="lead_archived",
        description=f"Lead '{lead.first_name}' was archived",
        activity_metadata={
            "archived_at": now.isoformat(),
        },
    )
    db.add(activity)

    try:
        await db.commit()
        await db.refresh(lead)
    except Exception:
        await db.rollback()
        logger.exception("Failed to archive lead %s", lead_id)
        raise HTTPException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to archive lead",
        )

    return await _serialize_lead(lead, current_user, membership, db)


@router.post(
    "/{lead_id}/restore",
    response_model=LeadResponse,
    summary="Restore an archived lead",
)
@router.post(
    "/{lead_id}/restore/",
    response_model=LeadResponse,
    include_in_schema=False,
)
@router.patch(
    "/{lead_id}/restore",
    response_model=LeadResponse,
    include_in_schema=False,
)
@router.patch(
    "/{lead_id}/restore/",
    response_model=LeadResponse,
    include_in_schema=False,
)
async def restore_lead(
    lead: Lead = Depends(require_lead_owner_or_admin),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadResponse:
    """Restore an archived lead within the system.

    - Only an admin of the system (ADMIN) or the lead's owner may restore that lead.
    - Shared EDIT or VIEW permissions are explicitly NOT sufficient.
    - Idempotent: Restoring an already active lead returns the current lead state without duplicate activity logs.
    - Preserves all lead attributes, owner_id, and LeadAccess sharing grants.
    - Transactionally logs a 'lead_restored' activity event.
    """
    if membership.role != OrgRole.ADMIN.value and lead.status == LeadStatus.ENROLLED.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Enrolled leads are locked. Only admins of the system can restore an enrolled lead.",
        )

    if lead.archived_at is None:
        # Already active; idempotent return without duplicate activity log
        return await _serialize_lead(lead, current_user, membership, db)

    now = datetime.now(timezone.utc)
    lead_id = lead.id

    lead.archived_at = None
    lead.updated_by_id = current_user.id
    lead.updated_at = now

    activity = LeadActivity(
        lead_id=lead_id,
        actor_id=current_user.id,
        activity_type="lead_restored",
        description=f"Lead '{lead.first_name}' was restored",
        activity_metadata={},
    )
    db.add(activity)

    try:
        await db.commit()
        await db.refresh(lead)
    except Exception:
        await db.rollback()
        logger.exception("Failed to restore lead %s", lead_id)
        raise HTTPException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to restore lead",
        )

    return await _serialize_lead(lead, current_user, membership, db)


# ---------------------------------------------------------------------------
# Phase 8.2 Endpoints: Lead Comments & Unified Activity Feed
# ---------------------------------------------------------------------------

@router.get(
    "/{lead_id}/activities",
    response_model=LeadTimelineResponse,
    summary="List chronological activities and comments for a lead",
)
@router.get(
    "/{lead_id}/activities/",
    response_model=LeadTimelineResponse,
    include_in_schema=False,
)
async def list_lead_activities(
    page: int = Query(1, ge=1, description="Page number (1-indexed)"),
    page_size: int = Query(50, ge=1, le=100, description="Items per page (max 100)"),
    entry_type: Literal["all", "comment", "activity"] = Query(
        "all",
        description="Filter timeline entries by kind: 'all', 'comment', or 'activity'",
    ),
    sort_order: Literal["asc", "desc"] = Query(
        "desc",
        description="Chronological sort direction ('asc' or 'desc')",
    ),
    lead: Lead = Depends(require_lead_view),
    db: AsyncSession = Depends(get_db),
) -> LeadTimelineResponse:
    """Return a unified chronological feed combining LeadComment and LeadActivity entries.

    - Accessible to any user with VIEW permission on the lead (Org Admin, Owner, VIEW/EDIT shares).
    - Works for both active and archived leads (read-only view).
    - Uses deterministic ordering (created_at, kind, id) to guarantee stable tie-breaking.
    - Excludes actor email addresses from the response payload.
    """
    comment_select = (
        select(
            LeadComment.id.label("id"),
            cast(literal("comment"), String(20)).label("kind"),
            LeadComment.lead_id.label("lead_id"),
            LeadComment.author_id.label("actor_id"),
            User.name.label("actor_name"),
            LeadComment.content.label("content"),
            cast(null(), String(50)).label("activity_type"),
            cast(null(), CompatibleJSON()).label("activity_metadata"),
            LeadComment.created_at.label("created_at"),
            LeadComment.updated_at.label("updated_at"),
        )
        .select_from(LeadComment)
        .outerjoin(User, LeadComment.author_id == User.id)
        .where(LeadComment.lead_id == lead.id)
    )

    activity_select = (
        select(
            LeadActivity.id.label("id"),
            cast(literal("activity"), String(20)).label("kind"),
            LeadActivity.lead_id.label("lead_id"),
            LeadActivity.actor_id.label("actor_id"),
            User.name.label("actor_name"),
            LeadActivity.description.label("content"),
            LeadActivity.activity_type.label("activity_type"),
            LeadActivity.activity_metadata.label("activity_metadata"),
            LeadActivity.created_at.label("created_at"),
            cast(null(), DateTime(timezone=True)).label("updated_at"),
        )
        .select_from(LeadActivity)
        .outerjoin(User, LeadActivity.actor_id == User.id)
        .where(LeadActivity.lead_id == lead.id)
    )

    if entry_type == "comment":
        feed_subq = comment_select.subquery()
    elif entry_type == "activity":
        feed_subq = activity_select.subquery()
    else:
        feed_subq = union_all(comment_select, activity_select).subquery()

    count_res = await db.execute(select(func.count()).select_from(feed_subq))
    total = int(count_res.scalar_one() or 0)

    if sort_order == "asc":
        order_clauses = (
            feed_subq.c.created_at.asc(),
            feed_subq.c.kind.asc(),
            feed_subq.c.id.asc(),
        )
    else:
        order_clauses = (
            feed_subq.c.created_at.desc(),
            feed_subq.c.kind.desc(),
            feed_subq.c.id.desc(),
        )

    offset = (page - 1) * page_size
    rows_stmt = (
        select(feed_subq)
        .order_by(*order_clauses)
        .offset(offset)
        .limit(page_size)
    )
    rows_res = await db.execute(rows_stmt)

    items: List[LeadTimelineItemResponse] = []
    for row in rows_res.mappings().all():
        metadata = row["activity_metadata"]
        if isinstance(metadata, str):
            try:
                metadata = json.loads(metadata)
            except Exception:
                metadata = None

        items.append(
            LeadTimelineItemResponse(
                id=row["id"],
                kind=row["kind"],
                lead_id=row["lead_id"],
                actor_id=row["actor_id"],
                actor_name=row["actor_name"],
                content=row["content"],
                activity_type=row["activity_type"],
                activity_metadata=metadata,
                created_at=row["created_at"],
                updated_at=row["updated_at"],
            )
        )

    return LeadTimelineResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/{lead_id}/comments",
    response_model=LeadTimelineItemResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Post a comment on a lead",
)
@router.post(
    "/{lead_id}/comments/",
    response_model=LeadTimelineItemResponse,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
async def create_lead_comment(
    body: LeadCommentCreate,
    lead: Lead = Depends(require_lead_edit),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadTimelineItemResponse:
    """Add a chronological comment to a lead.

    - Requires EDIT permission (Org Admin, Lead Owner, or explicit EDIT grant).
    - VIEW-only members receive HTTP 403 Forbidden.
    - Archived leads are read-only; posting comments on an archived lead returns HTTP 400 Bad Request.
    - Never duplicates comments into LeadActivity and never mutates Lead.notes.
    """
    if lead.archived_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot add comments to an archived lead",
        )

    comment = LeadComment(
        lead_id=lead.id,
        author_id=current_user.id,
        content=body.content,
    )
    db.add(comment)
    recipients = await get_lead_notification_recipients(
        db,
        lead,
        exclude_user_id=current_user.id,
    )
    if recipients:
        lead_label = format_lead_label(lead)
        snippet = body.content.strip()
        if len(snippet) > 90:
            snippet = f"{snippet[:87].rstrip()}..."
        await enqueue_notifications(
            db,
            system_id=lead.organization_id,
            recipient_user_ids=recipients,
            event_type="lead_commented",
            title="New comment on lead",
            message=f"{current_user.name} commented on {lead_label}: \"{snippet}\"",
            actor_id=current_user.id,
            lead_id=lead.id,
            lead_code=lead.lead_code,
        )
    try:
        await db.commit()
        await db.refresh(comment)
    except Exception:
        await db.rollback()
        logger.exception("Failed to create comment on lead %s", lead.id)
        raise HTTPException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to create comment",
        )

    return LeadTimelineItemResponse(
        id=comment.id,
        kind="comment",
        lead_id=comment.lead_id,
        actor_id=current_user.id,
        actor_name=current_user.name,
        content=comment.content,
        activity_type=None,
        activity_metadata=None,
        created_at=comment.created_at,
        updated_at=comment.updated_at,
    )


# ---------------------------------------------------------------------------
# Lead Services / Courses / Products Tracking Endpoints
# ---------------------------------------------------------------------------

@router.get(
    "/{lead_id}/services",
    response_model=LeadServiceListResponse,
    summary="List services, courses, and products owned by a lead",
)
@router.get(
    "/{lead_id}/services/",
    response_model=LeadServiceListResponse,
    include_in_schema=False,
)
async def list_lead_services(
    lead: Lead = Depends(require_lead_view),
    db: AsyncSession = Depends(get_db),
) -> LeadServiceListResponse:
    """Return all services/courses/products assigned to a lead ordered newest first."""
    stmt = (
        select(LeadService, User.name)
        .outerjoin(User, LeadService.added_by_id == User.id)
        .where(LeadService.lead_id == lead.id)
        .order_by(LeadService.created_at.desc(), LeadService.id.desc())
    )
    rows = (await db.execute(stmt)).all()
    items = [
        LeadServiceItemResponse(
            id=svc.id,
            lead_id=svc.lead_id,
            service_name=svc.service_name,
            added_by_id=svc.added_by_id,
            added_by_name=added_by_name,
            created_at=svc.created_at,
        )
        for svc, added_by_name in rows
    ]
    return LeadServiceListResponse(items=items, total=len(items))


@router.post(
    "/{lead_id}/services",
    response_model=LeadServiceItemResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Assign a service, course, or product to a lead",
)
@router.post(
    "/{lead_id}/services/",
    response_model=LeadServiceItemResponse,
    status_code=status.HTTP_201_CREATED,
    include_in_schema=False,
)
async def add_lead_service(
    body: LeadServiceCreate,
    lead: Lead = Depends(require_lead_edit),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadServiceItemResponse:
    """Assign another service, course, or product to a lead and record it in lead_services."""
    if membership.role != OrgRole.ADMIN.value and lead.status == LeadStatus.ENROLLED.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Enrolled leads are locked. Only admins of the system can edit or modify services on an enrolled lead.",
        )

    if lead.archived_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot add services or products to an archived lead",
        )

    now = datetime.now(timezone.utc)
    service_entry = LeadService(
        organization_id=lead.organization_id,
        lead_id=lead.id,
        service_name=body.service_name,
        added_by_id=current_user.id,
        created_at=now,
    )
    db.add(service_entry)

    lead.service_type = body.service_name
    lead.updated_by_id = current_user.id
    lead.updated_at = now

    db.add(
        LeadActivity(
            lead_id=lead.id,
            actor_id=current_user.id,
            activity_type="lead_service_added",
            description=f"Added service/product '{body.service_name}'",
            activity_metadata={"service_name": body.service_name},
        )
    )

    try:
        await db.commit()
        await db.refresh(service_entry)
    except Exception:
        await db.rollback()
        logger.exception("Failed to add service on lead %s", lead.id)
        raise HTTPException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to add service or product",
        )

    return LeadServiceItemResponse(
        id=service_entry.id,
        lead_id=service_entry.lead_id,
        service_name=service_entry.service_name,
        added_by_id=current_user.id,
        added_by_name=current_user.name,
        created_at=service_entry.created_at,
    )


@router.delete(
    "/{lead_id}/services/{service_id}",
    response_model=LeadServiceDeleteResponse,
    summary="Remove an assigned service, course, or product from a lead",
)
@router.delete(
    "/{lead_id}/services/{service_id}/",
    response_model=LeadServiceDeleteResponse,
    include_in_schema=False,
)
async def remove_lead_service(
    service_id: uuid.UUID,
    lead: Lead = Depends(require_lead_edit),
    membership: OrganizationMembership = Depends(get_current_system_membership),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> LeadServiceDeleteResponse:
    """Remove an assigned service/product entry from a lead and sync lead.service_type."""
    if membership.role != OrgRole.ADMIN.value and lead.status == LeadStatus.ENROLLED.value:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Enrolled leads are locked. Only admins of the system can edit or modify services on an enrolled lead.",
        )

    if lead.archived_at is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot remove services or products from an archived lead",
        )

    service_entry = (
        await db.execute(
            select(LeadService).where(
                LeadService.id == service_id,
                LeadService.lead_id == lead.id,
                LeadService.organization_id == lead.organization_id,
            )
        )
    ).scalar_one_or_none()
    if service_entry is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Service or product not found",
        )

    removed_name = service_entry.service_name
    now = datetime.now(timezone.utc)

    await db.delete(service_entry)
    await db.flush()

    latest_remaining = (
        await db.execute(
            select(LeadService.service_name)
            .where(LeadService.lead_id == lead.id)
            .order_by(LeadService.created_at.desc(), LeadService.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    lead.service_type = latest_remaining
    lead.updated_by_id = current_user.id
    lead.updated_at = now

    db.add(
        LeadActivity(
            lead_id=lead.id,
            actor_id=current_user.id,
            activity_type="lead_service_removed",
            description=f"Removed service/product '{removed_name}'",
            activity_metadata={"service_name": removed_name},
        )
    )

    try:
        await db.commit()
    except Exception:
        await db.rollback()
        logger.exception("Failed to remove service %s on lead %s", service_id, lead.id)
        raise HTTPException(
            status_code=http_status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Failed to remove service or product",
        )

    return LeadServiceDeleteResponse(lead_id=lead.id, service_id=service_id)
