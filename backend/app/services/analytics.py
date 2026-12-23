"""Shared analytics engine for TrackEdge ERP Dashboard and PDF Management Reports."""
from __future__ import annotations

import logging
import uuid
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.course_catalog import normalize_course_name
from app.models.crm import (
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
from app.schemas.dashboard import (
    AnalyticsBreakdownItem,
    AnalyticsOverviewKpis,
    AnalyticsPeriodComparison,
    AttentionLeadItem,
    CourseAndServiceAnalytics,
    DashboardAnalyticsFilterQuery,
    DashboardAnalyticsResponse,
    DashboardFilterOptions,
    DataQualitySection,
    DateRangePreset,
    FilterOptionValue,
    FinancialAnalyticsSection,
    FollowUpAnalyticsSection,
    FollowUpFilterOption,
    GeographicalBreakdownSection,
    GrowthTrendPoint,
    GrowthTrendSection,
    LeadAgeingBucket,
    LeadAgeingSection,
    MutuallyExclusiveFollowUpBucket,
    OwnerFilterOptionValue,
    TeamMemberPerformanceRow,
    TrendGranularity,
)
from app.schemas.lead import LeadStatus

logger = logging.getLogger(__name__)

UNSPECIFIED_SENTINEL = "__UNSPECIFIED__"
UNSPECIFIED_LABEL = "Unspecified"

CLOSED_LEAD_STATUSES: frozenset[str] = frozenset(
    {
        LeadStatus.ENROLLED.value,
        LeadStatus.NOT_INTERESTED.value,
        LeadStatus.WRONG_NUMBER.value,
    }
)

AGEING_BUCKET_DEFS: Tuple[Tuple[str, str, int, Optional[int]], ...] = (
    ("0_3", "0–3 days", 0, 3),
    ("4_7", "4–7 days", 4, 7),
    ("8_14", "8–14 days", 8, 14),
    ("15_30", "15–30 days", 15, 30),
    ("31_60", "31–60 days", 31, 60),
    ("60_plus", "More than 60 days", 61, None),
)

_TWO_PLACES = Decimal("0.01")


def _chunked(items: Sequence[Any], size: int = 300) -> Iterable[Sequence[Any]]:
    for idx in range(0, len(items), size):
        yield items[idx : idx + size]


def _round_money(val: Decimal) -> float:
    return float(val.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP))


def _pct(part: int, total: int) -> Optional[float]:
    if total <= 0:
        return None
    return round((part / total) * 100.0, 1)


def _money_pct(part: Decimal, total: Decimal) -> Optional[float]:
    if total <= Decimal("0"):
        return None
    return round(float((part / total) * Decimal("100")), 1)


def _delta_pct(current: int, previous: int) -> Optional[float]:
    if previous <= 0:
        return None
    return round(((current - previous) / previous) * 100.0, 1)


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _safe_zoneinfo(tz_name: Optional[str]) -> Tuple[ZoneInfo, str]:
    candidate = (tz_name or "").strip() or "Asia/Kolkata"
    try:
        return ZoneInfo(candidate), candidate
    except (ZoneInfoNotFoundError, KeyError, ValueError):
        return ZoneInfo("UTC"), "UTC"


def _local_day_start_utc(local_day: date, tz: ZoneInfo) -> datetime:
    return datetime.combine(local_day, time.min, tzinfo=tz).astimezone(timezone.utc)


def resolve_date_bounds(
    *,
    preset: DateRangePreset,
    start_date: Optional[date],
    end_date: Optional[date],
    tz: ZoneInfo,
    now_utc: datetime,
) -> Tuple[Optional[datetime], Optional[datetime], Optional[date], Optional[date], str]:
    """Resolve preset or custom local dates into half-open [start_utc, end_utc) bounds.

    Returns (start_utc, end_utc_exclusive, resolved_start_local, resolved_end_local, label).
    """
    local_today = now_utc.astimezone(tz).date()

    if preset == "all_time":
        return None, None, None, None, "All time"

    if preset == "today":
        s_day, e_day, label = local_today, local_today, "Today"
    elif preset == "yesterday":
        y = local_today - timedelta(days=1)
        s_day, e_day, label = y, y, "Yesterday"
    elif preset == "last_7_days":
        s_day, e_day, label = local_today - timedelta(days=6), local_today, "Last 7 days"
    elif preset == "last_30_days":
        s_day, e_day, label = local_today - timedelta(days=29), local_today, "Last 30 days"
    elif preset == "this_week":
        monday = local_today - timedelta(days=local_today.weekday())
        s_day, e_day, label = monday, local_today, "This week"
    elif preset == "last_week":
        this_mon = local_today - timedelta(days=local_today.weekday())
        prev_mon = this_mon - timedelta(days=7)
        s_day, e_day, label = prev_mon, this_mon - timedelta(days=1), "Last week"
    elif preset == "this_month":
        first = local_today.replace(day=1)
        s_day, e_day, label = first, local_today, "This month"
    elif preset == "last_month":
        first_this = local_today.replace(day=1)
        last_prev = first_this - timedelta(days=1)
        first_prev = last_prev.replace(day=1)
        s_day, e_day, label = first_prev, last_prev, "Last month"
    elif preset == "this_quarter":
        q_month = ((local_today.month - 1) // 3) * 3 + 1
        first_q = local_today.replace(month=q_month, day=1)
        s_day, e_day, label = first_q, local_today, "This quarter"
    elif preset == "this_year":
        first_y = local_today.replace(month=1, day=1)
        s_day, e_day, label = first_y, local_today, "This year"
    elif preset == "custom":
        s_day = start_date or end_date or local_today
        e_day = end_date or start_date or local_today
        if s_day > e_day:
            raise ValueError("Custom start date cannot be later than end date.")
        label = f"{s_day.isoformat()} to {e_day.isoformat()}"
    else:
        raise ValueError(f"Unsupported date preset: {preset}")

    start_utc = _local_day_start_utc(s_day, tz)
    end_utc_exclusive = _local_day_start_utc(e_day + timedelta(days=1), tz)
    return start_utc, end_utc_exclusive, s_day, e_day, label


def _lead_display_name(lead: Lead) -> str:
    return f"{lead.first_name} {lead.last_name}".strip() if lead.last_name else lead.first_name


def _lead_has_payment_record(lead: Lead) -> bool:
    if lead.payment_status in (LeadPaymentStatus.FULL.value, LeadPaymentStatus.PARTIAL.value):
        return True
    if lead.payment_paid_amount is not None:
        return True
    if lead.payment_remaining_amount is not None and float(lead.payment_remaining_amount) > 0:
        return True
    return False


def _lead_payment_decimals(lead: Lead) -> Tuple[Decimal, Decimal, Decimal]:
    paid = Decimal(str(lead.payment_paid_amount or 0))
    rem = Decimal(str(lead.payment_remaining_amount or 0))
    total = paid + rem
    return total, paid, rem


def _extract_courses_and_corporate(
    lead: Lead,
    lead_services: Sequence[str],
    catalog_normalized: Set[str],
) -> Tuple[Set[str], Set[str]]:
    """Return distinct (course_names, corporate_service_names) associated with a lead.

    Prevents double-counting when a lead appears multiple times in child tables and
    preserves legacy leads where course or custom service_type was entered without LeadService rows.
    """
    course_set: Set[str] = set()
    corp_set: Set[str] = set()

    primary_course = (lead.course or "").strip()
    primary_corp = (lead.service_name or "").strip()
    svc_type = (lead.service_type or "").strip()

    if primary_course:
        course_set.add(primary_course)
    if primary_corp:
        corp_set.add(primary_corp)

    for raw_name in lead_services:
        name = raw_name.strip()
        if not name:
            continue
        norm = normalize_course_name(name)
        if name == primary_corp and svc_type == "Corporate":
            corp_set.add(name)
        elif name == primary_course:
            course_set.add(name)
        elif norm in catalog_normalized or svc_type != "Corporate":
            if name != primary_corp:
                course_set.add(name)
        elif svc_type == "Corporate":
            corp_set.add(name)

    return course_set, corp_set


def _filter_leads(
    leads: Sequence[Lead],
    *,
    services_by_lead: Dict[uuid.UUID, List[str]],
    catalog_normalized: Set[str],
    filters: DashboardAnalyticsFilterQuery,
    start_utc: Optional[datetime],
    end_utc_exclusive: Optional[datetime],
    now_utc: datetime,
    tz: ZoneInfo,
    apply_date_bounds: bool = True,
) -> List[Lead]:
    """Apply all Dashboard/Report filters accurately in Python over already-authorized system leads."""
    local_today = now_utc.astimezone(tz).date()
    start_today_utc = _local_day_start_utc(local_today, tz)
    end_today_utc = _local_day_start_utc(local_today + timedelta(days=1), tz)
    end_7d_utc = now_utc + timedelta(days=7)

    status_set = set(filters.statuses)
    owner_set = set(filters.owner_ids)
    source_set = set(filters.sources)
    svc_type_set = set(filters.service_types)
    course_set = set(filters.courses)
    corp_set = set(filters.corporate_services)
    followup_set = set(filters.follow_up_statuses)
    city_set = set(filters.cities)
    state_set = set(filters.states)
    payment_set = set(filters.payment_statuses)

    matched: List[Lead] = []
    for lead in leads:
        if apply_date_bounds and (start_utc is not None or end_utc_exclusive is not None):
            created_utc = _ensure_utc(lead.created_at)
            if start_utc is not None and created_utc < start_utc:
                continue
            if end_utc_exclusive is not None and created_utc >= end_utc_exclusive:
                continue

        if status_set and lead.status not in status_set:
            continue
        if owner_set and lead.owner_id not in owner_set:
            continue

        if source_set:
            src_val = (lead.source_project or "").strip() or UNSPECIFIED_SENTINEL
            if src_val not in source_set:
                continue

        if svc_type_set:
            st_val = (lead.service_type or "").strip() or UNSPECIFIED_SENTINEL
            if st_val not in svc_type_set:
                continue

        if course_set or corp_set:
            lead_courses, lead_corps = _extract_courses_and_corporate(
                lead,
                services_by_lead.get(lead.id, []),
                catalog_normalized,
            )
            if course_set:
                if UNSPECIFIED_SENTINEL in course_set and not lead_courses:
                    pass
                elif not (lead_courses & course_set):
                    continue
            if corp_set:
                if UNSPECIFIED_SENTINEL in corp_set and not lead_corps:
                    pass
                elif not (lead_corps & corp_set):
                    continue

        if followup_set:
            nfu = _ensure_utc(lead.next_follow_up) if lead.next_follow_up is not None else None
            fu_match = False
            if "unscheduled" in followup_set and nfu is None:
                fu_match = True
            if nfu is not None:
                if "overdue" in followup_set and nfu < now_utc:
                    fu_match = True
                if "due_today" in followup_set and start_today_utc <= nfu < end_today_utc:
                    fu_match = True
                if "due_next_7_days" in followup_set and now_utc <= nfu <= end_7d_utc:
                    fu_match = True
                if "upcoming" in followup_set and nfu >= now_utc:
                    fu_match = True
            if not fu_match:
                continue

        if city_set:
            city_val = (lead.city or "").strip() or UNSPECIFIED_SENTINEL
            if city_val not in city_set:
                continue

        if state_set:
            state_val = (lead.state or "").strip() or UNSPECIFIED_SENTINEL
            if state_val not in state_set:
                continue

        if payment_set:
            if _lead_has_payment_record(lead):
                p_val = lead.payment_status or ("PARTIAL" if (lead.payment_remaining_amount or 0) > 0 else "FULL")
            else:
                p_val = "UNRECORDED"
            if p_val not in payment_set:
                continue

        matched.append(lead)

    return matched


def _bucket_key_and_label(dt_utc: datetime, granularity: TrendGranularity, tz: ZoneInfo) -> Tuple[str, str]:
    local_dt = dt_utc.astimezone(tz)
    d = local_dt.date()
    if granularity == "daily":
        return d.isoformat(), d.strftime("%d %b")
    if granularity == "weekly":
        monday = d - timedelta(days=d.weekday())
        return monday.isoformat(), f"Wk {monday.strftime('%d %b')}"
    if granularity == "monthly":
        return f"{d.year:04d}-{d.month:02d}", d.strftime("%b %Y")
    return f"{d.year:04d}", str(d.year)


def _iter_continuous_buckets(
    *,
    start_day: date,
    end_day: date,
    granularity: TrendGranularity,
) -> List[Tuple[str, str]]:
    buckets: List[Tuple[str, str]] = []
    if start_day > end_day:
        return buckets

    if granularity == "daily":
        if (end_day - start_day).days > 180:
            # Guard huge spans from producing unreadable 1000+ daily bars; callers still get populated buckets.
            return buckets
        cur = start_day
        while cur <= end_day:
            buckets.append((cur.isoformat(), cur.strftime("%d %b")))
            cur += timedelta(days=1)
    elif granularity == "weekly":
        cur = start_day - timedelta(days=start_day.weekday())
        end_mon = end_day - timedelta(days=end_day.weekday())
        if (end_mon - cur).days // 7 > 160:
            return buckets
        while cur <= end_mon:
            buckets.append((cur.isoformat(), f"Wk {cur.strftime('%d %b')}"))
            cur += timedelta(days=7)
    elif granularity == "monthly":
        y, m = start_day.year, start_day.month
        while (y, m) <= (end_day.year, end_day.month) and len(buckets) < 120:
            dt_m = date(y, m, 1)
            buckets.append((f"{y:04d}-{m:02d}", dt_m.strftime("%b %Y")))
            if m == 12:
                y += 1
                m = 1
            else:
                m += 1
    else:
        for y in range(start_day.year, min(end_day.year, start_day.year + 50) + 1):
            buckets.append((f"{y:04d}", str(y)))
    return buckets


async def _load_scoped_base(
    db: AsyncSession,
    *,
    system_id: uuid.UUID,
    user: User,
    is_admin: bool,
) -> Tuple[List[Lead], Dict[uuid.UUID, str], Dict[uuid.UUID, List[str]], Set[str], Dict[uuid.UUID, Tuple[str, str, bool]]]:
    """Load permitted active leads cleanly without Cartesian child joins."""
    lead_stmt: Select = (
        select(Lead)
        .where(
            Lead.organization_id == system_id,
            Lead.archived_at.is_(None),
        )
        .order_by(Lead.created_at.desc(), Lead.id.desc())
    )
    access_map: Dict[uuid.UUID, str] = {}

    if not is_admin:
        access_rows = (
            await db.execute(
                select(LeadAccess.lead_id, LeadAccess.permission).where(LeadAccess.user_id == user.id)
            )
        ).all()
        access_map = {lid: perm for lid, perm in access_rows}
        shared_ids = list(access_map.keys())
        if shared_ids:
            lead_stmt = lead_stmt.where(or_(Lead.owner_id == user.id, Lead.id.in_(shared_ids)))
        else:
            lead_stmt = lead_stmt.where(Lead.owner_id == user.id)

    leads = list((await db.execute(lead_stmt)).scalars().all())

    # Batch load LeadServices for scoped leads
    services_by_lead: Dict[uuid.UUID, List[str]] = defaultdict(list)
    lead_ids = [l.id for l in leads]
    for chunk in _chunked(lead_ids):
        svc_rows = (
            await db.execute(
                select(LeadService.lead_id, LeadService.service_name).where(
                    LeadService.lead_id.in_(chunk)
                )
            )
        ).all()
        for lid, svc_name in svc_rows:
            if svc_name and svc_name.strip():
                services_by_lead[lid].append(svc_name.strip())

    # Shared Course catalog normalized names
    course_names = list(
        (
            await db.execute(
                select(Course.name).where(Course.organization_id == system_id)
            )
        ).scalars().all()
    )
    catalog_normalized = {normalize_course_name(name) for name in course_names if name}

    # Users map (admins get all system members for team performance + owner labels;
    # regular users get only owners appearing in their accessible leads).
    users_map: Dict[uuid.UUID, Tuple[str, str, bool]] = {}
    if is_admin:
        user_rows = (
            await db.execute(
                select(User.id, User.name, User.email, User.is_active, OrganizationMembership.status)
                .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
                .where(OrganizationMembership.organization_id == system_id)
                .order_by(func.lower(User.name).asc(), User.id.asc())
            )
        ).all()
        for uid, uname, uemail, uactive, mstatus in user_rows:
            users_map[uid] = (uname, uemail, bool(uactive and mstatus == MembershipStatus.ACTIVE.value))
    else:
        owner_ids_needed = list({l.owner_id for l in leads})
        for chunk in _chunked(owner_ids_needed):
            user_rows = (
                await db.execute(
                    select(User.id, User.name, User.email, User.is_active).where(User.id.in_(chunk))
                )
            ).all()
            for uid, uname, uemail, uactive in user_rows:
                users_map[uid] = (uname, uemail, bool(uactive))

    return leads, access_map, services_by_lead, catalog_normalized, users_map


async def build_dashboard_analytics(
    db: AsyncSession,
    *,
    system_id: uuid.UUID,
    current_user: User,
    membership: OrganizationMembership,
    filters: DashboardAnalyticsFilterQuery,
    now_utc: Optional[datetime] = None,
) -> DashboardAnalyticsResponse:
    """Compute unified analytics for Dashboard UI and Admin PDF Management Reports."""
    is_admin = membership.role == OrgRole.ADMIN.value
    if not is_admin and filters.payment_statuses:
        raise PermissionError("Payment status filtering is restricted to system administrators.")

    ref_now = now_utc or datetime.now(timezone.utc)
    tz, resolved_tz_name = _safe_zoneinfo(filters.timezone)

    start_utc, end_utc_exclusive, resolved_start_day, resolved_end_day, date_label = resolve_date_bounds(
        preset=filters.date_preset,
        start_date=filters.start_date,
        end_date=filters.end_date,
        tz=tz,
        now_utc=ref_now,
    )

    all_accessible_leads, access_map, services_by_lead, catalog_normalized, users_map = (
        await _load_scoped_base(
            db,
            system_id=system_id,
            user=current_user,
            is_admin=is_admin,
        )
    )

    # Build permission-scoped filter dropdown options from ALL permitted leads (unfiltered by active selections)
    status_counts_all = Counter(l.status for l in all_accessible_leads)
    owner_counts_all = Counter(l.owner_id for l in all_accessible_leads)
    source_counts_all: Counter[str] = Counter()
    svc_type_counts_all: Counter[str] = Counter()
    course_counts_all: Counter[str] = Counter()
    corp_counts_all: Counter[str] = Counter()
    city_counts_all: Counter[str] = Counter()
    state_counts_all: Counter[str] = Counter()
    payment_counts_all: Counter[str] = Counter()

    for l in all_accessible_leads:
        source_counts_all[(l.source_project or "").strip() or UNSPECIFIED_SENTINEL] += 1
        svc_type_counts_all[(l.service_type or "").strip() or UNSPECIFIED_SENTINEL] += 1
        l_courses, l_corps = _extract_courses_and_corporate(
            l, services_by_lead.get(l.id, []), catalog_normalized
        )
        for c in l_courses:
            course_counts_all[c] += 1
        for cp in l_corps:
            corp_counts_all[cp] += 1
        if (l.city or "").strip():
            city_counts_all[(l.city or "").strip()] += 1
        if (l.state or "").strip():
            state_counts_all[(l.state or "").strip()] += 1
        if is_admin:
            if _lead_has_payment_record(l):
                p_code = l.payment_status or (
                    "PARTIAL" if (l.payment_remaining_amount or 0) > 0 else "FULL"
                )
            else:
                p_code = "UNRECORDED"
            payment_counts_all[p_code] += 1

    def _opts_from_counter(cnt: Counter[str], include_unspecified: bool = False) -> List[FilterOptionValue]:
        items: List[FilterOptionValue] = []
        for k, v in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0].lower())):
            if k == UNSPECIFIED_SENTINEL:
                continue
            items.append(FilterOptionValue(value=k, label=k, count=v))
        if include_unspecified and cnt.get(UNSPECIFIED_SENTINEL, 0) > 0:
            items.append(
                FilterOptionValue(
                    value=UNSPECIFIED_SENTINEL,
                    label=UNSPECIFIED_LABEL,
                    count=cnt[UNSPECIFIED_SENTINEL],
                )
            )
        return items

    owner_options: List[OwnerFilterOptionValue] = []
    for uid, (uname, uemail, is_act) in users_map.items():
        cnt = owner_counts_all.get(uid, 0)
        if not is_admin and cnt == 0:
            continue
        owner_options.append(
            OwnerFilterOptionValue(
                user_id=uid,
                name=uname,
                email=uemail,
                is_active=is_act,
                owned_count=cnt,
            )
        )
    owner_options.sort(key=lambda o: (-o.owned_count, o.name.lower()))

    payment_options: Optional[List[FilterOptionValue]] = None
    if is_admin:
        payment_options = [
            FilterOptionValue(value="FULL", label="Fully Paid", count=payment_counts_all.get("FULL", 0)),
            FilterOptionValue(value="PARTIAL", label="Partially Paid", count=payment_counts_all.get("PARTIAL", 0)),
            FilterOptionValue(value="UNRECORDED", label="Not Recorded", count=payment_counts_all.get("UNRECORDED", 0)),
        ]

    filter_options = DashboardFilterOptions(
        statuses=[
            FilterOptionValue(value=s.value, label=s.value, count=status_counts_all.get(s.value, 0))
            for s in LeadStatus
        ],
        owners=owner_options,
        sources=_opts_from_counter(source_counts_all, include_unspecified=True),
        service_types=_opts_from_counter(svc_type_counts_all, include_unspecified=True),
        courses=_opts_from_counter(course_counts_all, include_unspecified=False),
        corporate_services=_opts_from_counter(corp_counts_all, include_unspecified=False),
        cities=_opts_from_counter(city_counts_all, include_unspecified=False),
        states=_opts_from_counter(state_counts_all, include_unspecified=False),
        payment_statuses=payment_options,
    )

    # Filter matching leads
    matched = _filter_leads(
        all_accessible_leads,
        services_by_lead=services_by_lead,
        catalog_normalized=catalog_normalized,
        filters=filters,
        start_utc=start_utc,
        end_utc_exclusive=end_utc_exclusive,
        now_utc=ref_now,
        tz=tz,
        apply_date_bounds=True,
    )
    total_leads = len(matched)

    # Status counts & KPIs
    status_counter = Counter(l.status for l in matched)
    new_leads = status_counter.get(LeadStatus.NEW_LEADS.value, 0)
    interested_leads = status_counter.get(LeadStatus.INTERESTED.value, 0)
    prospects_leads = status_counter.get(LeadStatus.PROSPECTS.value, 0)
    enrolled_leads = status_counter.get(LeadStatus.ENROLLED.value, 0)
    enrolment_rate = _pct(enrolled_leads, total_leads)

    # Follow-up buckets (exact local calendar day in client tz)
    local_today = ref_now.astimezone(tz).date()
    start_today_utc = _local_day_start_utc(local_today, tz)
    end_today_utc = _local_day_start_utc(local_today + timedelta(days=1), tz)
    end_7d_utc = ref_now + timedelta(days=7)

    overdue_cnt = 0
    due_today_cnt = 0
    due_today_overdue_overlap = 0
    remaining_today_cnt = 0
    future_upcoming_cnt = 0
    due_next_7d_cnt = 0
    upcoming_cnt = 0
    unscheduled_cnt = 0
    attention_candidates: List[Tuple[datetime, Lead, str]] = []

    for l in matched:
        if l.next_follow_up is None:
            unscheduled_cnt += 1
            continue
        nfu = _ensure_utc(l.next_follow_up)
        is_overdue = nfu < ref_now
        is_due_today = start_today_utc <= nfu < end_today_utc

        if is_overdue:
            overdue_cnt += 1
            attention_candidates.append((nfu, l, "overdue"))
        else:
            upcoming_cnt += 1
            if nfu <= end_7d_utc:
                due_next_7d_cnt += 1
            if is_due_today:
                remaining_today_cnt += 1
                attention_candidates.append((nfu, l, "due_today"))
            else:
                future_upcoming_cnt += 1

        if is_due_today:
            due_today_cnt += 1
            if is_overdue:
                due_today_overdue_overlap += 1

    # Period-over-period cohort comparison (only when bounded Lead Creation Date range is active)
    if resolved_start_day is not None and resolved_end_day is not None:
        span_days = (resolved_end_day - resolved_start_day).days + 1
        prev_end_day = resolved_start_day - timedelta(days=1)
        prev_start_day = prev_end_day - timedelta(days=span_days - 1)
        prev_start_utc = _local_day_start_utc(prev_start_day, tz)
        prev_end_utc_excl = _local_day_start_utc(prev_end_day + timedelta(days=1), tz)

        prev_matched = _filter_leads(
            all_accessible_leads,
            services_by_lead=services_by_lead,
            catalog_normalized=catalog_normalized,
            filters=filters,
            start_utc=prev_start_utc,
            end_utc_exclusive=prev_end_utc_excl,
            now_utc=ref_now,
            tz=tz,
            apply_date_bounds=True,
        )
        prev_enrolled = sum(1 for l in prev_matched if l.status == LeadStatus.ENROLLED.value)
        period_comparison = AnalyticsPeriodComparison(
            comparison_available=True,
            current_label=f"{resolved_start_day.isoformat()} to {resolved_end_day.isoformat()}",
            previous_label=f"{prev_start_day.isoformat()} to {prev_end_day.isoformat()}",
            leads_created_current=total_leads,
            leads_created_previous=len(prev_matched),
            leads_created_delta_pct=_delta_pct(total_leads, len(prev_matched)),
            enrolled_cohort_current=enrolled_leads,
            enrolled_cohort_previous=prev_enrolled,
            enrolled_cohort_delta_pct=_delta_pct(enrolled_leads, prev_enrolled),
        )
    else:
        period_comparison = AnalyticsPeriodComparison(
            comparison_available=False,
            reason="Comparison requires a bounded Lead Creation Date range (select a date preset instead of All time).",
        )

    kpis = AnalyticsOverviewKpis(
        total_leads=total_leads,
        new_leads=new_leads,
        interested_leads=interested_leads,
        prospects_leads=prospects_leads,
        enrolled_leads=enrolled_leads,
        enrolment_rate=enrolment_rate,
        overdue_follow_ups=overdue_cnt,
        due_today_follow_ups=due_today_cnt,
        due_today_overdue_overlap=due_today_overdue_overlap,
        leads_created_in_period=total_leads,
        unscheduled_follow_ups=unscheduled_cnt,
        upcoming_follow_ups=upcoming_cnt,
        due_next_7_days_follow_ups=due_next_7d_cnt,
        period_comparison=period_comparison,
    )

    # Batch load LeadActivity & LeadComment timestamps for matched leads (and period activities)
    matched_ids = [l.id for l in matched]
    matched_id_set = set(matched_ids)
    enrolment_transitions_by_lead: Dict[uuid.UUID, datetime] = {}
    last_touch_by_lead: Dict[uuid.UUID, datetime] = {
        l.id: _ensure_utc(l.created_at) for l in matched
    }
    comments_in_period = 0
    status_changes_in_period = 0

    for chunk in _chunked(matched_ids):
        act_rows = (
            await db.execute(
                select(
                    LeadActivity.lead_id,
                    LeadActivity.activity_type,
                    LeadActivity.activity_metadata,
                    LeadActivity.created_at,
                ).where(LeadActivity.lead_id.in_(chunk))
            )
        ).all()
        for lid, act_type, meta, created_at in act_rows:
            act_dt = _ensure_utc(created_at)
            if act_dt > last_touch_by_lead.get(lid, act_dt):
                last_touch_by_lead[lid] = act_dt

            in_bounds = (
                (start_utc is None or act_dt >= start_utc)
                and (end_utc_exclusive is None or act_dt < end_utc_exclusive)
            )
            if act_type == "lead_status_changed":
                if in_bounds:
                    status_changes_in_period += 1
                if isinstance(meta, dict) and meta.get("new_status") == LeadStatus.ENROLLED.value:
                    prev_recorded = enrolment_transitions_by_lead.get(lid)
                    if prev_recorded is None or act_dt > prev_recorded:
                        enrolment_transitions_by_lead[lid] = act_dt

        cmt_rows = (
            await db.execute(
                select(LeadComment.lead_id, LeadComment.created_at).where(
                    LeadComment.lead_id.in_(chunk)
                )
            )
        ).all()
        for lid, created_at in cmt_rows:
            cmt_dt = _ensure_utc(created_at)
            if cmt_dt > last_touch_by_lead.get(lid, cmt_dt):
                last_touch_by_lead[lid] = cmt_dt
            if (start_utc is None or cmt_dt >= start_utc) and (
                end_utc_exclusive is None or cmt_dt < end_utc_exclusive
            ):
                comments_in_period += 1

    # Lead Growth Trend & Recorded Enrolment Transitions
    created_buckets: Counter[str] = Counter()
    bucket_labels: Dict[str, str] = {}
    for l in matched:
        bk, bl = _bucket_key_and_label(_ensure_utc(l.created_at), filters.granularity, tz)
        created_buckets[bk] += 1
        bucket_labels[bk] = bl

    # Enrolment transition events apply date bounds to transition timestamp (if reliable logs exist)
    enrolled_leads_objs = [l for l in matched if l.status == LeadStatus.ENROLLED.value]
    logged_enrolled_count = sum(1 for l in enrolled_leads_objs if l.id in enrolment_transitions_by_lead)
    unlogged_enrolled_count = len(enrolled_leads_objs) - logged_enrolled_count
    enrolment_series_available = logged_enrolled_count > 0

    enrol_buckets: Counter[str] = Counter()
    if enrolment_series_available:
        for l in enrolled_leads_objs:
            t_dt = enrolment_transitions_by_lead.get(l.id)
            if t_dt is None:
                continue
            bk, bl = _bucket_key_and_label(t_dt, filters.granularity, tz)
            enrol_buckets[bk] += 1
            bucket_labels.setdefault(bk, bl)

    continuous: List[Tuple[str, str]] = []
    if resolved_start_day is not None and resolved_end_day is not None:
        continuous = _iter_continuous_buckets(
            start_day=resolved_start_day,
            end_day=resolved_end_day,
            granularity=filters.granularity,
        )
    elif matched:
        min_day = min(_ensure_utc(l.created_at).astimezone(tz).date() for l in matched)
        max_day = max(_ensure_utc(l.created_at).astimezone(tz).date() for l in matched)
        continuous = _iter_continuous_buckets(
            start_day=min_day,
            end_day=max_day,
            granularity=filters.granularity,
        )

    ordered_pairs: List[Tuple[str, str]]
    if continuous:
        seen_keys = {k for k, _ in continuous}
        extra = [(k, bucket_labels[k]) for k in sorted(bucket_labels.keys()) if k not in seen_keys]
        ordered_pairs = continuous + extra
    else:
        ordered_pairs = [(k, bucket_labels[k]) for k in sorted(bucket_labels.keys())]

    trend_series = [
        GrowthTrendPoint(
            bucket_key=bk,
            label=bl,
            leads_created=created_buckets.get(bk, 0),
            recorded_enrolments=enrol_buckets.get(bk, 0) if enrolment_series_available else None,
        )
        for bk, bl in ordered_pairs
    ]

    if not enrolled_leads_objs:
        enrol_note = "No Enrolled leads in matching scope."
    elif not enrolment_series_available:
        enrol_note = (
            f"All {len(enrolled_leads_objs)} enrolled lead(s) were created directly as Enrolled without a "
            "status-transition timestamp; Lead.updated_at is intentionally excluded."
        )
    elif unlogged_enrolled_count > 0:
        enrol_note = (
            f"Plots {logged_enrolled_count} recorded status-change enrolments; "
            f"{unlogged_enrolled_count} lead(s) created directly as Enrolled are excluded."
        )
    else:
        enrol_note = "Enrolment points reflect exact status-change audit timestamps to Enrolled."

    growth_trend = GrowthTrendSection(
        granularity=filters.granularity,
        date_basis="Lead Creation Date",
        series=trend_series,
        enrolment_series_available=enrolment_series_available,
        enrolment_series_note=enrol_note,
    )

    # Status Distribution (all 7 canonical statuses)
    status_distribution = [
        AnalyticsBreakdownItem(
            key=s.value,
            label=s.value,
            total_leads=status_counter.get(s.value, 0),
            enrolled_leads=status_counter.get(s.value, 0) if s == LeadStatus.ENROLLED else 0,
            enrolment_rate=100.0 if (s == LeadStatus.ENROLLED and status_counter.get(s.value, 0) > 0) else None,
            pct_of_leads=_pct(status_counter.get(s.value, 0), total_leads),
        )
        for s in LeadStatus
    ]

    # Source Analytics (dynamic + Unspecified)
    src_tot: Counter[str] = Counter()
    src_enr: Counter[str] = Counter()
    for l in matched:
        k = (l.source_project or "").strip() or UNSPECIFIED_SENTINEL
        src_tot[k] += 1
        if l.status == LeadStatus.ENROLLED.value:
            src_enr[k] += 1

    source_analytics = [
        AnalyticsBreakdownItem(
            key=k,
            label=UNSPECIFIED_LABEL if k == UNSPECIFIED_SENTINEL else k,
            total_leads=cnt,
            enrolled_leads=src_enr.get(k, 0),
            enrolment_rate=_pct(src_enr.get(k, 0), cnt),
            pct_of_leads=_pct(cnt, total_leads),
        )
        for k, cnt in sorted(
            src_tot.items(),
            key=lambda kv: (kv[0] == UNSPECIFIED_SENTINEL, -kv[1], kv[0].lower()),
        )
    ]

    # Course & Service Analytics (distinct leads per category/course/service)
    st_tot: Counter[str] = Counter()
    st_enr: Counter[str] = Counter()
    crs_tot: Counter[str] = Counter()
    crs_enr: Counter[str] = Counter()
    corp_tot: Counter[str] = Counter()
    corp_enr: Counter[str] = Counter()
    multi_course_lead_count = 0

    for l in matched:
        st_key = (l.service_type or "").strip() or UNSPECIFIED_SENTINEL
        st_tot[st_key] += 1
        is_enr = l.status == LeadStatus.ENROLLED.value
        if is_enr:
            st_enr[st_key] += 1

        l_courses, l_corps = _extract_courses_and_corporate(
            l, services_by_lead.get(l.id, []), catalog_normalized
        )
        if len(l_courses) > 1:
            multi_course_lead_count += 1
        for c_name in l_courses:
            crs_tot[c_name] += 1
            if is_enr:
                crs_enr[c_name] += 1
        for cp_name in l_corps:
            corp_tot[cp_name] += 1
            if is_enr:
                corp_enr[cp_name] += 1

    service_type_rows = [
        AnalyticsBreakdownItem(
            key=k,
            label=UNSPECIFIED_LABEL if k == UNSPECIFIED_SENTINEL else k,
            total_leads=cnt,
            enrolled_leads=st_enr.get(k, 0),
            enrolment_rate=_pct(st_enr.get(k, 0), cnt),
            pct_of_leads=_pct(cnt, total_leads),
        )
        for k, cnt in sorted(
            st_tot.items(),
            key=lambda kv: (kv[0] == UNSPECIFIED_SENTINEL, -kv[1], kv[0].lower()),
        )
    ]

    most_enquired_courses = [
        AnalyticsBreakdownItem(
            key=k,
            label=k,
            total_leads=cnt,
            enrolled_leads=crs_enr.get(k, 0),
            enrolment_rate=_pct(crs_enr.get(k, 0), cnt),
            pct_of_leads=_pct(cnt, total_leads),
        )
        for k, cnt in sorted(crs_tot.items(), key=lambda kv: (-kv[1], kv[0].lower()))
    ]

    most_enrolled_courses = sorted(
        most_enquired_courses,
        key=lambda item: (-item.enrolled_leads, -(item.enrolment_rate or 0.0), -item.total_leads, item.label.lower()),
    )

    corporate_service_rows = [
        AnalyticsBreakdownItem(
            key=k,
            label=k,
            total_leads=cnt,
            enrolled_leads=corp_enr.get(k, 0),
            enrolment_rate=_pct(corp_enr.get(k, 0), cnt),
            pct_of_leads=_pct(cnt, total_leads),
        )
        for k, cnt in sorted(corp_tot.items(), key=lambda kv: (-kv[1], kv[0].lower()))
    ]

    course_sum = sum(crs_tot.values())
    multi_course_exceeds = course_sum > total_leads
    if multi_course_lead_count > 0:
        course_disclosure = (
            f"Counts distinct leads per course. {multi_course_lead_count} lead(s) hold multiple course assignments, "
            "so category sums may exceed Total Leads."
        )
    else:
        course_disclosure = "Counts distinct matching leads associated with each course or corporate service."

    course_service_section = CourseAndServiceAnalytics(
        service_types=service_type_rows,
        most_enquired_courses=most_enquired_courses,
        most_enrolled_courses=most_enrolled_courses,
        corporate_services=corporate_service_rows,
        multi_course_total_exceeds_leads=multi_course_exceeds,
        multi_course_lead_count=multi_course_lead_count,
        disclosure=course_disclosure,
    )

    # Follow-Up Analytics & Immediate Attention Leads
    mutually_exclusive_buckets = [
        MutuallyExclusiveFollowUpBucket(
            key="overdue",
            label="Overdue",
            count=overdue_cnt,
            pct_of_leads=_pct(overdue_cnt, total_leads),
        ),
        MutuallyExclusiveFollowUpBucket(
            key="remaining_today",
            label="Remaining Today",
            count=remaining_today_cnt,
            pct_of_leads=_pct(remaining_today_cnt, total_leads),
        ),
        MutuallyExclusiveFollowUpBucket(
            key="future_upcoming",
            label="Future Scheduled",
            count=future_upcoming_cnt,
            pct_of_leads=_pct(future_upcoming_cnt, total_leads),
        ),
        MutuallyExclusiveFollowUpBucket(
            key="unscheduled",
            label="Unscheduled",
            count=unscheduled_cnt,
            pct_of_leads=_pct(unscheduled_cnt, total_leads),
        ),
    ]

    attention_candidates.sort(key=lambda item: (item[0], item[1].lead_code))
    attention_items: List[AttentionLeadItem] = []
    for nfu_dt, l, bucket in attention_candidates[:15]:
        perm: Any = (
            "ADMIN"
            if is_admin
            else ("OWNER" if l.owner_id == current_user.id else (access_map.get(l.id) or "VIEW"))
        )
        owner_meta = users_map.get(l.owner_id)
        attention_items.append(
            AttentionLeadItem(
                id=l.id,
                lead_code=l.lead_code,
                full_name=_lead_display_name(l),
                status=l.status,
                owner_name=owner_meta[0] if owner_meta else "Unknown",
                phone_1=l.phone_1,
                next_follow_up=nfu_dt.isoformat(),
                bucket="overdue" if bucket == "overdue" else "due_today",
                current_user_permission=perm,
            )
        )

    follow_up_section = FollowUpAnalyticsSection(
        mutually_exclusive_buckets=mutually_exclusive_buckets,
        overdue_count=overdue_cnt,
        due_today_count=due_today_cnt,
        due_today_overdue_overlap=due_today_overdue_overlap,
        due_next_7_days_count=due_next_7d_cnt,
        upcoming_count=upcoming_cnt,
        unscheduled_count=unscheduled_cnt,
        attention_leads=attention_items,
    )

    # Lead Ageing (Open leads only, computed strictly from created_at)
    open_leads = [l for l in matched if l.status not in CLOSED_LEAD_STATUSES]
    closed_excluded_count = total_leads - len(open_leads)
    age_counts: Counter[str] = Counter()
    for l in open_leads:
        age_days = max(0, (ref_now - _ensure_utc(l.created_at)).days)
        for key, _lbl, low, high in AGEING_BUCKET_DEFS:
            if age_days >= low and (high is None or age_days <= high):
                age_counts[key] += 1
                break

    lead_ageing = LeadAgeingSection(
        open_leads_count=len(open_leads),
        closed_excluded_count=closed_excluded_count,
        note=(
            "Lead age measures elapsed time since lead creation (created_at) across open statuses only "
            "(excludes Enrolled, Not Interested, and Wrong Number; distinct from time spent in current stage)."
        ),
        buckets=[
            LeadAgeingBucket(
                key=key,
                label=lbl,
                count=age_counts.get(key, 0),
                pct_of_open_leads=_pct(age_counts.get(key, 0), len(open_leads)),
            )
            for key, lbl, _low, _high in AGEING_BUCKET_DEFS
        ],
    )

    # Geographical Analytics
    city_tot: Counter[str] = Counter()
    city_enr: Counter[str] = Counter()
    state_tot: Counter[str] = Counter()
    state_enr: Counter[str] = Counter()
    country_tot: Counter[str] = Counter()
    country_enr: Counter[str] = Counter()

    for l in matched:
        is_enr = l.status == LeadStatus.ENROLLED.value
        c_key = (l.city or "").strip() or UNSPECIFIED_SENTINEL
        s_key = (l.state or "").strip() or UNSPECIFIED_SENTINEL
        co_key = (l.country or "").strip() or UNSPECIFIED_SENTINEL

        city_tot[c_key] += 1
        state_tot[s_key] += 1
        country_tot[co_key] += 1
        if is_enr:
            city_enr[c_key] += 1
            state_enr[s_key] += 1
            country_enr[co_key] += 1

    def _geo_list(tot: Counter[str], enr: Counter[str]) -> List[AnalyticsBreakdownItem]:
        return [
            AnalyticsBreakdownItem(
                key=k,
                label=UNSPECIFIED_LABEL if k == UNSPECIFIED_SENTINEL else k,
                total_leads=cnt,
                enrolled_leads=enr.get(k, 0),
                enrolment_rate=_pct(enr.get(k, 0), cnt),
                pct_of_leads=_pct(cnt, total_leads),
            )
            for k, cnt in sorted(
                tot.items(),
                key=lambda kv: (kv[0] == UNSPECIFIED_SENTINEL, -kv[1], kv[0].lower()),
            )
        ]

    geographical = GeographicalBreakdownSection(
        top_cities=_geo_list(city_tot, city_enr),
        top_states=_geo_list(state_tot, state_enr),
        countries=_geo_list(country_tot, country_enr),
    )

    # Data Quality & Activity Insights (aggregate counts only; zero comment contents leaked)
    missing_source_count = sum(1 for l in matched if not (l.source_project or "").strip())
    missing_service_or_course_count = sum(
        1
        for l in matched
        if not (l.course or "").strip()
        and not (l.service_name or "").strip()
        and len(services_by_lead.get(l.id, [])) == 0
    )
    stale_cutoff = ref_now - timedelta(days=14)
    open_stale_14d_count = sum(
        1
        for l in open_leads
        if last_touch_by_lead.get(l.id, _ensure_utc(l.created_at)) < stale_cutoff
    )

    data_quality = DataQualitySection(
        missing_source_count=missing_source_count,
        unscheduled_followup_count=unscheduled_cnt,
        missing_service_or_course_count=missing_service_or_course_count,
        open_stale_14d_count=open_stale_14d_count,
        comments_count_in_period=comments_in_period,
        status_changes_count_in_period=status_changes_in_period,
        activity_date_basis_note=(
            f"Comments & status-change activity totals reflect events logged during '{date_label}' "
            "across the matching leads."
        ),
    )

    # Admin-only Financials & Team Performance
    financial_analytics: Optional[FinancialAnalyticsSection] = None
    team_performance: Optional[List[TeamMemberPerformanceRow]] = None

    if is_admin:
        total_fees_dec = Decimal("0.00")
        total_paid_dec = Decimal("0.00")
        total_rem_dec = Decimal("0.00")
        full_cnt = 0
        partial_cnt = 0
        unrec_cnt = 0

        for l in matched:
            if not _lead_has_payment_record(l):
                unrec_cnt += 1
                continue
            l_tot, l_paid, l_rem = _lead_payment_decimals(l)
            total_fees_dec += l_tot
            total_paid_dec += l_paid
            total_rem_dec += l_rem
            if l.payment_status == LeadPaymentStatus.FULL.value or (l_rem <= 0 and l.payment_status is None):
                full_cnt += 1
            else:
                partial_cnt += 1

        financial_analytics = FinancialAnalyticsSection(
            total_recorded_fees=_round_money(total_fees_dec),
            payments_received=_round_money(total_paid_dec),
            outstanding_payments=_round_money(total_rem_dec),
            collection_rate=_money_pct(total_paid_dec, total_fees_dec),
            fully_paid_leads=full_cnt,
            partially_paid_leads=partial_cnt,
            unrecorded_payment_leads=unrec_cnt,
            explanation=(
                "Represents cumulative recorded fee balances across matching leads (filtered by Lead Creation Date), "
                "not period-specific cashflow transactions. Unrecorded payments are tracked separately and never counted as unpaid."
            ),
        )

        # Team Performance strictly attributes by current lead.owner_id (no shared-lead inflation)
        leads_by_owner: Dict[uuid.UUID, List[Lead]] = defaultdict(list)
        for l in matched:
            leads_by_owner[l.owner_id].append(l)

        team_rows: List[TeamMemberPerformanceRow] = []
        all_owner_ids = set(users_map.keys()) | set(leads_by_owner.keys())
        for uid in all_owner_ids:
            u_meta = users_map.get(uid)
            uname = u_meta[0] if u_meta else "Unknown User"
            uemail = u_meta[1] if u_meta else ""
            uact = u_meta[2] if u_meta else False
            o_leads = leads_by_owner.get(uid, [])
            if not uact and len(o_leads) == 0:
                continue

            o_status = Counter(l.status for l in o_leads)
            o_overdue = sum(
                1 for l in o_leads if l.next_follow_up is not None and _ensure_utc(l.next_follow_up) < ref_now
            )
            o_upcoming = sum(
                1 for l in o_leads if l.next_follow_up is not None and _ensure_utc(l.next_follow_up) >= ref_now
            )
            o_unsched = sum(1 for l in o_leads if l.next_follow_up is None)
            o_paid = Decimal("0.00")
            o_rem = Decimal("0.00")
            for l in o_leads:
                if _lead_has_payment_record(l):
                    _, lp, lr = _lead_payment_decimals(l)
                    o_paid += lp
                    o_rem += lr

            o_enr = o_status.get(LeadStatus.ENROLLED.value, 0)
            team_rows.append(
                TeamMemberPerformanceRow(
                    user_id=uid,
                    name=uname,
                    email=uemail,
                    is_active=uact,
                    total_owned_leads=len(o_leads),
                    new_leads=o_status.get(LeadStatus.NEW_LEADS.value, 0),
                    interested=o_status.get(LeadStatus.INTERESTED.value, 0),
                    prospects=o_status.get(LeadStatus.PROSPECTS.value, 0),
                    enrolled=o_enr,
                    enrolment_rate=_pct(o_enr, len(o_leads)),
                    overdue_follow_ups=o_overdue,
                    upcoming_follow_ups=o_upcoming,
                    unscheduled_follow_ups=o_unsched,
                    payments_received=_round_money(o_paid),
                    outstanding_payments=_round_money(o_rem),
                )
            )
        team_rows.sort(key=lambda r: (-r.total_owned_leads, -r.enrolled, r.name.lower()))
        team_performance = team_rows

    # Human-readable Active Filters summary
    applied_filters: List[str] = [f"Lead Creation Date: {date_label} ({resolved_tz_name})"]
    if filters.statuses:
        applied_filters.append(f"Status: {', '.join(filters.statuses)}")
    if filters.owner_ids:
        owner_labels = [users_map[uid][0] if uid in users_map else str(uid) for uid in filters.owner_ids]
        applied_filters.append(f"Owner: {', '.join(owner_labels)}")
    if filters.sources:
        lbls = [UNSPECIFIED_LABEL if x == UNSPECIFIED_SENTINEL else x for x in filters.sources]
        applied_filters.append(f"Lead Source: {', '.join(lbls)}")
    if filters.service_types:
        lbls = [UNSPECIFIED_LABEL if x == UNSPECIFIED_SENTINEL else x for x in filters.service_types]
        applied_filters.append(f"Service Type: {', '.join(lbls)}")
    if filters.courses:
        applied_filters.append(f"Course: {', '.join(filters.courses)}")
    if filters.corporate_services:
        applied_filters.append(f"Corporate Service: {', '.join(filters.corporate_services)}")
    if filters.follow_up_statuses:
        applied_filters.append(f"Follow-Up: {', '.join(filters.follow_up_statuses)}")
    if filters.cities:
        applied_filters.append(f"City: {', '.join(filters.cities)}")
    if filters.states:
        applied_filters.append(f"State: {', '.join(filters.states)}")
    if is_admin and filters.payment_statuses:
        applied_filters.append(f"Payment Status: {', '.join(filters.payment_statuses)}")

    return DashboardAnalyticsResponse(
        generated_at=ref_now.isoformat(),
        timezone=resolved_tz_name,
        is_admin=is_admin,
        scope_label="System-Wide Leads (Admin)" if is_admin else "My Owned & Shared Leads",
        date_preset=filters.date_preset,
        resolved_start_date=resolved_start_day.isoformat() if resolved_start_day else None,
        resolved_end_date=resolved_end_day.isoformat() if resolved_end_day else None,
        date_basis="Lead Creation Date",
        applied_filters=applied_filters,
        filter_options=filter_options,
        kpis=kpis,
        growth_trend=growth_trend,
        status_distribution=status_distribution,
        source_analytics=source_analytics,
        course_and_service_analytics=course_service_section,
        follow_up_analytics=follow_up_section,
        lead_ageing=lead_ageing,
        geographical=geographical,
        data_quality=data_quality,
        financial_analytics=financial_analytics,
        team_performance=team_performance,
    )
