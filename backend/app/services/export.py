"""Admin-only lead data export service supporting CSV, Excel (.xlsx), JSON, and PDF."""
from __future__ import annotations

import csv
import io
import json
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape as xml_escape

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.crm import (
    Lead,
    LeadAccess,
    LeadActivity,
    LeadComment,
    LeadService,
    OrganizationMembership,
    User,
)
from app.schemas.export import (
    ExportCategoryDescriptor,
    ExportFieldDescriptor,
    ExportFormat,
    ExportMetadataResponse,
    ExportOwnerOption,
    LeadExportRequest,
)
from app.schemas.lead import LeadStatus


@dataclass(frozen=True)
class ExportFieldSpec:
    key: str
    label: str
    category_key: str
    is_related: bool = False
    description: Optional[str] = None
    width_hint: int = 20


EXPORT_CATEGORIES_META: Tuple[Tuple[str, str, str], ...] = (
    ("contact", "Contact Details", "Lead ID, full name, primary/alternate phone numbers, and email."),
    ("service", "Profile, Course & Service", "Occupation, degree/field, institute/company, role, service type, course, and source."),
    ("pipeline", "Status, Follow-Up & Dates", "Pipeline status, scheduled follow-up, created/updated/archived timestamps, and notes."),
    ("ownership", "Ownership & Sharing", "Lead owner, audit users, and explicit shared Edit/View permissions."),
    ("payment", "Payment Tracking", "Admin-recorded enrollment payment status, paid amount, remaining balance, and total fee."),
    ("location", "Location", "City, state, country, street address, and postal/PIN code."),
    ("related", "Related History Logs", "Services/courses history, chronological comments, and audit activity logs."),
)

EXPORT_FIELDS: Tuple[ExportFieldSpec, ...] = (
    # Contact
    ExportFieldSpec("lead_code", "Lead ID", "contact", width_hint=14),
    ExportFieldSpec("first_name", "First Name", "contact", width_hint=18),
    ExportFieldSpec("last_name", "Last Name", "contact", width_hint=18),
    ExportFieldSpec("full_name", "Full Name", "contact", width_hint=24),
    ExportFieldSpec("phone_1", "Phone 1", "contact", width_hint=18),
    ExportFieldSpec("phone_2", "Phone 2", "contact", width_hint=18),
    ExportFieldSpec("email", "Email", "contact", width_hint=28),
    # Profile & Service
    ExportFieldSpec("occupation", "Occupation", "service", width_hint=22),
    ExportFieldSpec("degree_field", "Degree & Field", "service", width_hint=26),
    ExportFieldSpec("company_institute", "Univ/Inst or Company", "service", width_hint=26),
    ExportFieldSpec("role", "Role", "service", width_hint=20),
    ExportFieldSpec("service_type", "Service Type", "service", width_hint=16),
    ExportFieldSpec("course", "Course Name", "service", width_hint=32),
    ExportFieldSpec("service_name", "Service Name", "service", width_hint=28),
    ExportFieldSpec("source_project", "Lead Source", "service", width_hint=28),
    # Pipeline & Dates
    ExportFieldSpec("status", "Status", "pipeline", width_hint=16),
    ExportFieldSpec("next_follow_up", "Next Follow-Up (UTC)", "pipeline", width_hint=22),
    ExportFieldSpec("created_at", "Created At (UTC)", "pipeline", width_hint=22),
    ExportFieldSpec("updated_at", "Updated At (UTC)", "pipeline", width_hint=22),
    ExportFieldSpec("archived_at", "Archived At (UTC)", "pipeline", width_hint=22),
    ExportFieldSpec("notes", "Static Notes", "pipeline", width_hint=36),
    # Ownership & Sharing
    ExportFieldSpec("owner_name", "Owner Name", "ownership", width_hint=22),
    ExportFieldSpec("owner_email", "Owner Email", "ownership", width_hint=26),
    ExportFieldSpec("created_by_name", "Created By", "ownership", width_hint=20),
    ExportFieldSpec("updated_by_name", "Updated By", "ownership", width_hint=20),
    ExportFieldSpec(
        "shared_access",
        "Shared Access (Users & Edit/View)",
        "ownership",
        is_related=True,
        description="Includes explicit LeadAccess grants per lead (and dedicated sheet in Excel / array in JSON).",
        width_hint=34,
    ),
    # Payment
    ExportFieldSpec("payment_status", "Payment Status", "payment", width_hint=16),
    ExportFieldSpec("payment_paid_amount", "Paid Amount", "payment", width_hint=15),
    ExportFieldSpec("payment_remaining_amount", "Remaining Amount", "payment", width_hint=16),
    ExportFieldSpec("payment_total_amount", "Total Fee", "payment", width_hint=15),
    ExportFieldSpec("payment_updated_at", "Payment Updated At (UTC)", "payment", width_hint=22),
    # Location
    ExportFieldSpec("city", "City", "location", width_hint=16),
    ExportFieldSpec("state", "State", "location", width_hint=16),
    ExportFieldSpec("country", "Country", "location", width_hint=16),
    ExportFieldSpec("address", "Address", "location", width_hint=32),
    ExportFieldSpec("postal_code", "Pin", "location", width_hint=12),
    # Related Logs
    ExportFieldSpec(
        "services_history",
        "Services & Courses History",
        "related",
        is_related=True,
        description="All LeadService records assigned to each lead.",
        width_hint=36,
    ),
    ExportFieldSpec(
        "comments_history",
        "Comments History",
        "related",
        is_related=True,
        description="All user comments posted on each lead.",
        width_hint=40,
    ),
    ExportFieldSpec(
        "activities_history",
        "Activity Audit Log",
        "related",
        is_related=True,
        description="Timeline audit entries (status changes, shares, transfers, services).",
        width_hint=40,
    ),
)

EXPORT_FIELD_MAP: Dict[str, ExportFieldSpec] = {f.key: f for f in EXPORT_FIELDS}
SUPPORTED_FORMATS: Tuple[ExportFormat, ...] = ("csv", "xlsx", "json", "pdf")


def _format_dt_utc(dt: Optional[datetime]) -> str:
    if dt is None:
        return ""
    normalized = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return normalized.strftime("%Y-%m-%d %H:%M UTC")


def _format_dt_iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    normalized = dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)
    return normalized.isoformat().replace("+00:00", "Z")


def _csv_safe_cell(val: Any) -> str:
    if val is None:
        return ""
    text = str(val)
    if not text:
        return ""
    # Defend against Excel formula injection while keeping normal +91... phone numbers intact
    first = text[0]
    if first in ("=", "@", "\t", "\r"):
        return f"'{text}"
    if first in ("+", "-") and not text[1:].replace(" ", "").replace("-", "").replace("(", "").replace(")", "").replace(".", "").isdigit():
        return f"'{text}"
    return text


def _build_filtered_lead_query(
    *,
    system_id: uuid.UUID,
    status_filter: Optional[LeadStatus],
    owner_id: Optional[uuid.UUID],
    include_archived: bool,
) -> Select:
    stmt = select(Lead).where(Lead.organization_id == system_id)
    if not include_archived:
        stmt = stmt.where(Lead.archived_at.is_(None))
    if status_filter is not None:
        stmt = stmt.where(Lead.status == status_filter.value)
    if owner_id is not None:
        stmt = stmt.where(Lead.owner_id == owner_id)
    return stmt.order_by(Lead.created_at.desc(), Lead.id.desc())


def _describe_active_filters(
    *,
    status_filter: Optional[LeadStatus],
    owner_name: Optional[str],
    owner_id: Optional[uuid.UUID],
    include_archived: bool,
) -> List[str]:
    filters = [
        f"Status: {status_filter.value}" if status_filter is not None else "Status: All Statuses",
        f"Owner: {owner_name}" if owner_id is not None and owner_name else "Owner: All Owners",
        "Archive Scope: Active + Archived" if include_archived else "Archive Scope: Active Leads Only",
    ]
    return filters


async def _load_system_users_map(
    db: AsyncSession,
    system_id: uuid.UUID,
) -> tuple[List[ExportOwnerOption], Dict[uuid.UUID, User]]:
    stmt = (
        select(User)
        .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
        .where(OrganizationMembership.organization_id == system_id)
        .order_by(func.lower(User.name).asc(), User.id.asc())
    )
    users = list((await db.execute(stmt)).scalars().all())
    by_id = {u.id: u for u in users}
    options = [
        ExportOwnerOption(
            user_id=u.id,
            name=u.name,
            email=u.email,
            is_active=u.is_active,
        )
        for u in users
    ]
    return options, by_id


async def get_export_metadata(
    db: AsyncSession,
    *,
    system_id: uuid.UUID,
    status_filter: Optional[LeadStatus],
    owner_id: Optional[uuid.UUID],
    include_archived: bool,
) -> ExportMetadataResponse:
    """Return live filter match count, active filter descriptions, owners, and field groups."""
    owners, users_by_id = await _load_system_users_map(db, system_id)
    if owner_id is not None and owner_id not in users_by_id:
        raise ValueError("Selected lead owner does not belong to this system.")

    count_stmt = select(func.count(Lead.id)).where(Lead.organization_id == system_id)
    if not include_archived:
        count_stmt = count_stmt.where(Lead.archived_at.is_(None))
    if status_filter is not None:
        count_stmt = count_stmt.where(Lead.status == status_filter.value)
    if owner_id is not None:
        count_stmt = count_stmt.where(Lead.owner_id == owner_id)

    matching_count = int((await db.scalar(count_stmt)) or 0)
    owner_name = users_by_id[owner_id].name if owner_id is not None else None
    active_filters = _describe_active_filters(
        status_filter=status_filter,
        owner_name=owner_name,
        owner_id=owner_id,
        include_archived=include_archived,
    )

    fields_by_cat: Dict[str, List[ExportFieldDescriptor]] = {}
    for spec in EXPORT_FIELDS:
        fields_by_cat.setdefault(spec.category_key, []).append(
            ExportFieldDescriptor(
                key=spec.key,
                label=spec.label,
                category_key=spec.category_key,
                is_related=spec.is_related,
                description=spec.description,
            )
        )

    categories = [
        ExportCategoryDescriptor(
            key=cat_key,
            label=cat_label,
            description=cat_desc,
            fields=fields_by_cat.get(cat_key, []),
        )
        for cat_key, cat_label, cat_desc in EXPORT_CATEGORIES_META
    ]

    return ExportMetadataResponse(
        matching_count=matching_count,
        active_filters=active_filters,
        formats=list(SUPPORTED_FORMATS),
        owners=owners,
        categories=categories,
    )


def resolve_selected_fields(req: LeadExportRequest) -> List[ExportFieldSpec]:
    """Resolve and validate selected fields in canonical column order."""
    if req.mode == "all":
        return list(EXPORT_FIELDS)

    unknown = [k for k in req.fields if k not in EXPORT_FIELD_MAP]
    if unknown:
        raise ValueError(f"Unknown export field(s): {', '.join(unknown)}")

    requested = set(req.fields)
    resolved = [spec for spec in EXPORT_FIELDS if spec.key in requested]
    if not resolved:
        raise ValueError("Select at least one export field.")
    return resolved


async def _hydrate_related_records(
    db: AsyncSession,
    *,
    lead_ids: Sequence[uuid.UUID],
    include_access: bool,
    include_services: bool,
    include_comments: bool,
    include_activities: bool,
) -> tuple[
    Dict[uuid.UUID, List[dict]],
    Dict[uuid.UUID, List[dict]],
    Dict[uuid.UUID, List[dict]],
    Dict[uuid.UUID, List[dict]],
]:
    access_map: Dict[uuid.UUID, List[dict]] = {}
    services_map: Dict[uuid.UUID, List[dict]] = {}
    comments_map: Dict[uuid.UUID, List[dict]] = {}
    activities_map: Dict[uuid.UUID, List[dict]] = {}

    if not lead_ids:
        return access_map, services_map, comments_map, activities_map

    # Chunk IN-clauses cleanly to stay safe on large exports in SQLite/PostgreSQL
    chunk_size = 400
    for i in range(0, len(lead_ids), chunk_size):
        chunk = list(lead_ids[i : i + chunk_size])

        if include_access:
            rows = (
                await db.execute(
                    select(LeadAccess, User.name, User.email)
                    .join(User, LeadAccess.user_id == User.id)
                    .where(LeadAccess.lead_id.in_(chunk))
                    .order_by(LeadAccess.created_at.asc())
                )
            ).all()
            for grant, u_name, u_email in rows:
                access_map.setdefault(grant.lead_id, []).append(
                    {
                        "user_id": str(grant.user_id),
                        "user_name": u_name,
                        "user_email": u_email,
                        "permission": grant.permission,
                        "granted_at": _format_dt_iso(grant.created_at),
                    }
                )

        if include_services:
            rows = (
                await db.execute(
                    select(LeadService, User.name)
                    .outerjoin(User, LeadService.added_by_id == User.id)
                    .where(LeadService.lead_id.in_(chunk))
                    .order_by(LeadService.created_at.asc(), LeadService.id.asc())
                )
            ).all()
            for svc, added_name in rows:
                services_map.setdefault(svc.lead_id, []).append(
                    {
                        "service_name": svc.service_name,
                        "added_by": added_name,
                        "created_at": _format_dt_iso(svc.created_at),
                    }
                )

        if include_comments:
            rows = (
                await db.execute(
                    select(LeadComment, User.name)
                    .outerjoin(User, LeadComment.author_id == User.id)
                    .where(LeadComment.lead_id.in_(chunk))
                    .order_by(LeadComment.created_at.asc(), LeadComment.id.asc())
                )
            ).all()
            for cmt, author_name in rows:
                comments_map.setdefault(cmt.lead_id, []).append(
                    {
                        "author": author_name or "Deleted user",
                        "content": cmt.content,
                        "created_at": _format_dt_iso(cmt.created_at),
                    }
                )

        if include_activities:
            rows = (
                await db.execute(
                    select(LeadActivity, User.name)
                    .outerjoin(User, LeadActivity.actor_id == User.id)
                    .where(LeadActivity.lead_id.in_(chunk))
                    .order_by(LeadActivity.created_at.asc(), LeadActivity.id.asc())
                )
            ).all()
            for act, actor_name in rows:
                activities_map.setdefault(act.lead_id, []).append(
                    {
                        "activity_type": act.activity_type,
                        "description": act.description,
                        "actor": actor_name or "System",
                        "created_at": _format_dt_iso(act.created_at),
                    }
                )

    return access_map, services_map, comments_map, activities_map


def _build_flat_row(
    lead: Lead,
    *,
    users_by_id: Dict[uuid.UUID, User],
    access_items: List[dict],
    service_items: List[dict],
    comment_items: List[dict],
    activity_items: List[dict],
    selected_keys: Sequence[str],
    for_json: bool = False,
) -> Dict[str, Any]:
    owner_user = users_by_id.get(lead.owner_id)
    creator_user = users_by_id.get(lead.created_by_id) if lead.created_by_id else None
    updater_user = users_by_id.get(lead.updated_by_id) if lead.updated_by_id else None
    full_name = f"{lead.first_name} {lead.last_name}".strip() if lead.last_name else lead.first_name
    degree_display = lead.degree_field or (
        lead.specialization
        if lead.service_type == "Training"
        else " - ".join([p for p in (lead.course, lead.specialization) if p]) or None
    )

    dt_fmt = _format_dt_iso if for_json else _format_dt_utc
    record: Dict[str, Any] = {}

    scalar_values: Dict[str, Any] = {
        "lead_code": lead.lead_code or str(lead.id),
        "first_name": lead.first_name,
        "last_name": lead.last_name,
        "full_name": full_name,
        "phone_1": lead.phone_1,
        "phone_2": lead.phone_2,
        "email": lead.email,
        "occupation": lead.occupation,
        "degree_field": degree_display,
        "company_institute": lead.company_institute,
        "role": lead.role,
        "service_type": lead.service_type,
        "course": lead.course,
        "service_name": lead.service_name,
        "source_project": lead.source_project,
        "status": lead.status,
        "next_follow_up": dt_fmt(lead.next_follow_up),
        "created_at": dt_fmt(lead.created_at),
        "updated_at": dt_fmt(lead.updated_at),
        "archived_at": dt_fmt(lead.archived_at),
        "notes": lead.notes,
        "owner_name": owner_user.name if owner_user else str(lead.owner_id),
        "owner_email": owner_user.email if owner_user else None,
        "created_by_name": creator_user.name if creator_user else None,
        "updated_by_name": updater_user.name if updater_user else None,
        "payment_status": lead.payment_status,
        "payment_paid_amount": lead.payment_paid_amount,
        "payment_remaining_amount": lead.payment_remaining_amount,
        "payment_total_amount": lead.payment_total_amount,
        "payment_updated_at": dt_fmt(lead.payment_updated_at),
        "city": lead.city,
        "state": lead.state,
        "country": lead.country,
        "address": lead.address,
        "postal_code": lead.postal_code,
    }

    for key in selected_keys:
        if key in scalar_values:
            val = scalar_values[key]
            record[key] = val if (for_json or val is not None) else ""
        elif key == "shared_access":
            if for_json:
                record[key] = access_items
            else:
                record[key] = "; ".join(
                    f"{a['user_name']} ({a['permission']})" for a in access_items
                )
        elif key == "services_history":
            if for_json:
                record[key] = service_items
            else:
                record[key] = "; ".join(s["service_name"] for s in service_items)
        elif key == "comments_history":
            if for_json:
                record[key] = comment_items
            else:
                record[key] = " | ".join(
                    f"{c['author']}: {c['content']}" for c in comment_items
                )
        elif key == "activities_history":
            if for_json:
                record[key] = activity_items
            else:
                record[key] = " | ".join(
                    f"{a['actor']} - {a['description']}" for a in activity_items
                )

    return record


def _build_csv_bytes(
    *,
    specs: Sequence[ExportFieldSpec],
    rows: Sequence[Dict[str, Any]],
) -> bytes:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([spec.label for spec in specs])
    for row in rows:
        writer.writerow([_csv_safe_cell(row.get(spec.key, "")) for spec in specs])
    return buf.getvalue().encode("utf-8-sig")


def _build_xlsx_bytes(
    *,
    specs: Sequence[ExportFieldSpec],
    flat_rows: Sequence[Dict[str, Any]],
    leads: Sequence[Lead],
    users_by_id: Dict[uuid.UUID, User],
    access_map: Dict[uuid.UUID, List[dict]],
    services_map: Dict[uuid.UUID, List[dict]],
    comments_map: Dict[uuid.UUID, List[dict]],
    activities_map: Dict[uuid.UUID, List[dict]],
    exported_at: datetime,
    actor: User,
    active_filters: Sequence[str],
) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Leads Export"

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Arial", size=10, color="111827")

    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 24

    for col_idx, spec in enumerate(specs, start=1):
        cell = ws.cell(row=1, column=col_idx, value=spec.label)
        cell.font = header_font
        cell.fill = header_fill
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)

    money_keys = {"payment_paid_amount", "payment_remaining_amount", "payment_total_amount"}
    text_keys = {"phone_1", "phone_2", "postal_code", "lead_code"}

    col_widths: Dict[int, int] = {idx: max(12, min(spec.width_hint, 42)) for idx, spec in enumerate(specs, start=1)}

    for row_idx, row_data in enumerate(flat_rows, start=2):
        for col_idx, spec in enumerate(specs, start=1):
            val = row_data.get(spec.key, "")
            if val == "":
                val = None
            cell = ws.cell(row=row_idx, column=col_idx, value=val)
            cell.font = body_font
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if spec.key in text_keys:
                cell.number_format = "@"
            elif spec.key in money_keys and isinstance(val, (int, float)):
                cell.number_format = "#,##0.00"
            if val is not None:
                line_len = max((len(part) for part in str(val).splitlines()), default=0)
                col_widths[col_idx] = max(col_widths[col_idx], min(line_len + 3, 46))

    for col_idx, width in col_widths.items():
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    # Sheet 2: Export Summary
    ws_sum = wb.create_sheet("Export Summary")
    sum_rows = [
        ("Report Title", "TrackEdge ERP — Admin Lead Data Export"),
        ("Generated At", _format_dt_utc(exported_at)),
        ("Exported By", f"{actor.name} ({actor.email})"),
        ("Matching Leads Exported", len(leads)),
        ("Applied Filters", " | ".join(active_filters)),
        ("Selected Columns", ", ".join(spec.label for spec in specs)),
    ]
    for r_idx, (k, v) in enumerate(sum_rows, start=1):
        c1 = ws_sum.cell(row=r_idx, column=1, value=k)
        c1.font = Font(name="Arial", size=10, bold=True, color="0F172A")
        c2 = ws_sum.cell(row=r_idx, column=2, value=v)
        c2.font = body_font
        c2.alignment = Alignment(wrap_text=True)
    ws_sum.column_dimensions["A"].width = 26
    ws_sum.column_dimensions["B"].width = 72

    # Helper to append related sheets cleanly
    selected_set = {s.key for s in specs}

    def add_related_sheet(title: str, headers: Sequence[str], items: Sequence[Sequence[Any]]) -> None:
        sheet = wb.create_sheet(title)
        sheet.freeze_panes = "A2"
        sheet.row_dimensions[1].height = 22
        for c_i, h in enumerate(headers, start=1):
            hc = sheet.cell(row=1, column=c_i, value=h)
            hc.font = header_font
            hc.fill = header_fill
            sheet.column_dimensions[get_column_letter(c_i)].width = 24
        for r_i, vals in enumerate(items, start=2):
            for c_i, val in enumerate(vals, start=1):
                dc = sheet.cell(row=r_i, column=c_i, value=val)
                dc.font = body_font
                dc.alignment = Alignment(vertical="top", wrap_text=True)

    lead_label_map = {
        lead.id: (
            lead.lead_code or str(lead.id),
            f"{lead.first_name} {lead.last_name}".strip() if lead.last_name else lead.first_name,
        )
        for lead in leads
    }

    if "shared_access" in selected_set:
        access_rows = []
        for lead in leads:
            code, name = lead_label_map[lead.id]
            owner_name = users_by_id[lead.owner_id].name if lead.owner_id in users_by_id else str(lead.owner_id)
            for a in access_map.get(lead.id, []):
                access_rows.append((code, name, owner_name, a["user_name"], a["user_email"], a["permission"], a["granted_at"]))
        add_related_sheet(
            "Shared Access",
            ("Lead ID", "Lead Name", "Owner", "Shared User", "Shared Email", "Permission", "Granted At (UTC)"),
            access_rows,
        )

    if "services_history" in selected_set:
        svc_rows = []
        for lead in leads:
            code, name = lead_label_map[lead.id]
            for s in services_map.get(lead.id, []):
                svc_rows.append((code, name, s["service_name"], s["added_by"] or "", s["created_at"]))
        add_related_sheet(
            "Services & Courses",
            ("Lead ID", "Lead Name", "Service / Course", "Added By", "Added At (UTC)"),
            svc_rows,
        )

    if "comments_history" in selected_set:
        cmt_rows = []
        for lead in leads:
            code, name = lead_label_map[lead.id]
            for c in comments_map.get(lead.id, []):
                cmt_rows.append((code, name, c["author"], c["content"], c["created_at"]))
        add_related_sheet(
            "Comments",
            ("Lead ID", "Lead Name", "Author", "Comment", "Created At (UTC)"),
            cmt_rows,
        )

    if "activities_history" in selected_set:
        act_rows = []
        for lead in leads:
            code, name = lead_label_map[lead.id]
            for a in activities_map.get(lead.id, []):
                act_rows.append((code, name, a["activity_type"], a["description"], a["actor"], a["created_at"]))
        add_related_sheet(
            "Activities",
            ("Lead ID", "Lead Name", "Activity Type", "Description", "Actor", "Timestamp (UTC)"),
            act_rows,
        )

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


class _NumberedStatementCanvas(rl_canvas.Canvas):
    """ReportLab canvas adding statement footer with 'Page X of Y' and generation stamp."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_page_states: List[dict] = []

    def showPage(self) -> None:
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_page_footer(total_pages)
            super().showPage()
        super().save()

    def _draw_page_footer(self, total_pages: int) -> None:
        page_w, _ = self._pagesize
        self.saveState()
        self.setStrokeColor(colors.HexColor("#CBD5E1"))
        self.setLineWidth(0.5)
        self.line(14 * mm, 13 * mm, page_w - 14 * mm, 13 * mm)
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#475569"))
        self.drawString(14 * mm, 8.5 * mm, "TrackEdge ERP — Confidential Lead Data Export")
        self.drawRightString(
            page_w - 14 * mm,
            8.5 * mm,
            f"Page {self._pageNumber} of {total_pages}",
        )
        self.restoreState()


def _build_pdf_bytes(
    *,
    specs: Sequence[ExportFieldSpec],
    flat_rows: Sequence[Dict[str, Any]],
    exported_at: datetime,
    actor: User,
    active_filters: Sequence[str],
) -> bytes:
    """Render a selectable-text, multi-page statement-style PDF using ReportLab Platypus."""
    buf = io.BytesIO()
    page_size = landscape(A4)
    doc = SimpleDocTemplate(
        buf,
        pagesize=page_size,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=18 * mm,
        title="TrackEdge ERP — Lead Data Export",
        author=actor.name,
    )

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "StatementTitle",
        parent=styles["Heading1"],
        fontName="Helvetica-Bold",
        fontSize=15,
        leading=18,
        textColor=colors.HexColor("#0F172A"),
        spaceAfter=4,
    )
    meta_style = ParagraphStyle(
        "StatementMeta",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8.5,
        leading=12,
        textColor=colors.HexColor("#334155"),
    )
    cell_hdr_style = ParagraphStyle(
        "TableHdr",
        parent=styles["Normal"],
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=10,
        textColor=colors.white,
        wordWrap="CJK",
    )
    cell_body_style = ParagraphStyle(
        "TableBody",
        parent=styles["Normal"],
        fontName="Helvetica",
        fontSize=8,
        leading=10.5,
        textColor=colors.HexColor("#0F172A"),
        wordWrap="CJK",
    )
    section_title_style = ParagraphStyle(
        "LeadCardHdr",
        parent=styles["Heading3"],
        fontName="Helvetica-Bold",
        fontSize=9.5,
        leading=12,
        textColor=colors.HexColor("#0F172A"),
        spaceBefore=6,
        spaceAfter=3,
    )

    usable_width = page_size[0] - (28 * mm)
    story: List[Any] = []

    story.append(Paragraph("TrackEdge ERP — Lead Data Statement", title_style))
    meta_lines = (
        f"<b>Generated:</b> {xml_escape(_format_dt_utc(exported_at))} &nbsp;|&nbsp; "
        f"<b>Exported By:</b> {xml_escape(actor.name)} ({xml_escape(actor.email)}) &nbsp;|&nbsp; "
        f"<b>Matching Leads:</b> {len(flat_rows)}<br/>"
        f"<b>Applied Filters:</b> {xml_escape(' | '.join(active_filters))}<br/>"
        f"<b>Included Fields ({len(specs)}):</b> {xml_escape(', '.join(s.label for s in specs))}"
    )
    meta_box = Table([[Paragraph(meta_lines, meta_style)]], colWidths=[usable_width])
    meta_box.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
                ("TOPPADDING", (0, 0), (-1, -1), 6),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(meta_box)
    story.append(Spacer(1, 8))

    if not flat_rows:
        story.append(Paragraph("No leads match the selected filters.", cell_body_style))
        doc.build(story, canvasmaker=_NumberedStatementCanvas)
        return buf.getvalue()

    # If <= 9 columns fit nicely side-by-side in landscape statement table;
    # otherwise render a clean 2-column statement block per lead so long text & all fields remain legible without horizontal clipping.
    if len(specs) <= 9:
        total_weight = sum(max(12, spec.width_hint) for spec in specs)
        col_widths = [usable_width * (max(12, spec.width_hint) / total_weight) for spec in specs]
        table_data: List[List[Any]] = [
            [Paragraph(xml_escape(spec.label), cell_hdr_style) for spec in specs]
        ]
        for row_data in flat_rows:
            table_data.append(
                [
                    Paragraph(
                        xml_escape(str(row_data.get(spec.key) or "—")).replace("\n", "<br/>"),
                        cell_body_style,
                    )
                    for spec in specs
                ]
            )

        tbl = Table(table_data, colWidths=col_widths, repeatRows=1)
        tbl.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#CBD5E1")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(tbl)
    else:
        key_w = usable_width * 0.24
        val_w = usable_width * 0.76
        for idx, row_data in enumerate(flat_rows, start=1):
            heading_id = row_data.get("lead_code") or f"Row {idx}"
            heading_name = row_data.get("full_name") or row_data.get("first_name") or ""
            title_txt = f"Lead #{idx}: {heading_id}" + (f" — {heading_name}" if heading_name else "")
            story.append(Paragraph(xml_escape(title_txt), section_title_style))

            kv_rows = []
            for spec in specs:
                val = row_data.get(spec.key)
                display = str(val) if val not in (None, "") else "—"
                kv_rows.append(
                    [
                        Paragraph(f"<b>{xml_escape(spec.label)}</b>", cell_body_style),
                        Paragraph(xml_escape(display).replace("\n", "<br/>"), cell_body_style),
                    ]
                )

            kv_tbl = Table(kv_rows, colWidths=[key_w, val_w])
            kv_tbl.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#F1F5F9")),
                        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
                        ("LEFTPADDING", (0, 0), (-1, -1), 6),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ]
                )
            )
            story.append(kv_tbl)
            story.append(Spacer(1, 6))

    doc.build(story, canvasmaker=_NumberedStatementCanvas)
    return buf.getvalue()


async def generate_leads_export(
    db: AsyncSession,
    *,
    system_id: uuid.UUID,
    actor: User,
    request: LeadExportRequest,
) -> tuple[bytes, str, str]:
    """Query filtered system leads + related records and render the requested export file."""
    specs = resolve_selected_fields(request)
    selected_keys = [s.key for s in specs]
    selected_set = set(selected_keys)

    _, users_by_id = await _load_system_users_map(db, system_id)
    if request.owner_id is not None and request.owner_id not in users_by_id:
        raise ValueError("Selected lead owner does not belong to this system.")

    lead_stmt = _build_filtered_lead_query(
        system_id=system_id,
        status_filter=request.status,
        owner_id=request.owner_id,
        include_archived=request.include_archived,
    )
    leads = list((await db.execute(lead_stmt)).scalars().all())
    lead_ids = [lead.id for lead in leads]

    access_map, services_map, comments_map, activities_map = await _hydrate_related_records(
        db,
        lead_ids=lead_ids,
        include_access=("shared_access" in selected_set),
        include_services=("services_history" in selected_set),
        include_comments=("comments_history" in selected_set),
        include_activities=("activities_history" in selected_set),
    )

    exported_at = datetime.now(timezone.utc)
    owner_name = users_by_id[request.owner_id].name if request.owner_id is not None else None
    active_filters = _describe_active_filters(
        status_filter=request.status,
        owner_name=owner_name,
        owner_id=request.owner_id,
        include_archived=request.include_archived,
    )
    stamp = exported_at.strftime("%Y%m%d-%H%M%S")

    if request.format == "json":
        json_rows = [
            _build_flat_row(
                lead,
                users_by_id=users_by_id,
                access_items=access_map.get(lead.id, []),
                service_items=services_map.get(lead.id, []),
                comment_items=comments_map.get(lead.id, []),
                activity_items=activities_map.get(lead.id, []),
                selected_keys=selected_keys,
                for_json=True,
            )
            for lead in leads
        ]
        payload = {
            "metadata": {
                "exported_at": _format_dt_iso(exported_at),
                "exported_by": {"name": actor.name, "email": actor.email},
                "total_leads": len(leads),
                "active_filters": active_filters,
                "included_fields": [s.label for s in specs],
                "included_related_records": [s.label for s in specs if s.is_related],
            },
            "leads": json_rows,
        }
        return (
            json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8"),
            "application/json",
            f"trackedge-leads-export-{stamp}.json",
        )

    flat_rows = [
        _build_flat_row(
            lead,
            users_by_id=users_by_id,
            access_items=access_map.get(lead.id, []),
            service_items=services_map.get(lead.id, []),
            comment_items=comments_map.get(lead.id, []),
            activity_items=activities_map.get(lead.id, []),
            selected_keys=selected_keys,
            for_json=False,
        )
        for lead in leads
    ]

    if request.format == "csv":
        return (
            _build_csv_bytes(specs=specs, rows=flat_rows),
            "text/csv; charset=utf-8",
            f"trackedge-leads-export-{stamp}.csv",
        )

    if request.format == "xlsx":
        return (
            _build_xlsx_bytes(
                specs=specs,
                flat_rows=flat_rows,
                leads=leads,
                users_by_id=users_by_id,
                access_map=access_map,
                services_map=services_map,
                comments_map=comments_map,
                activities_map=activities_map,
                exported_at=exported_at,
                actor=actor,
                active_filters=active_filters,
            ),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            f"trackedge-leads-export-{stamp}.xlsx",
        )

    if request.format == "pdf":
        return (
            _build_pdf_bytes(
                specs=specs,
                flat_rows=flat_rows,
                exported_at=exported_at,
                actor=actor,
                active_filters=active_filters,
            ),
            "application/pdf",
            f"trackedge-leads-export-{stamp}.pdf",
        )

    raise ValueError(f"Unsupported export format: {request.format}")
