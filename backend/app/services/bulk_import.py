"""Excel template generation, validation, and atomic commit services for Bulk Add Leads."""
from __future__ import annotations

import io
import re
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation
from pydantic import BaseModel, EmailStr, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.course_catalog import ensure_system_courses_seeded, normalize_course_name
from app.models.crm import (
    Course,
    Lead,
    LeadAccess,
    LeadActivity,
    LeadPermission,
    LeadService,
    MembershipStatus,
    OrganizationMembership,
    OrgRole,
    User,
)
from app.schemas.bulk_import import (
    BulkImportCommitRequest,
    BulkImportCommitResponse,
    BulkImportedLeadSummary,
    BulkImportPreviewResponse,
    BulkLeadParsedRowResponse,
)
from app.schemas.lead import LeadOccupation, LeadStatus, validate_phone_number
from app.services.notifications import enqueue_notifications, format_lead_label

MAX_BULK_ROWS = 500
STARTER_WORKBOOK_PATH = (
    Path(__file__).resolve().parents[3] / "inspire" / "Bulk-add-leads.xlsx"
)

ALLOWED_BULK_STATUSES: Tuple[str, ...] = tuple(
    s.value for s in LeadStatus if s != LeadStatus.ENROLLED
)
SERVICE_TYPE_OPTIONS: Tuple[str, ...] = ("Training", "Corporate")
OCCUPATION_OPTIONS: Tuple[str, ...] = tuple(o.value for o in LeadOccupation)
DEFAULT_LEAD_SOURCE_SUGGESTIONS: Tuple[str, ...] = (
    "Website Enquiry",
    "Google Ads",
    "Meta Ads",
    "Organic Google Search",
    "Email marketing & cold email campaigns",
    "Outbound calls / cold calling",
    "WhatsApp",
    "LinkedIn & Social Media",
    "Referral",
    "Events & Webinars",
)


class _EmailCheckModel(BaseModel):
    email: EmailStr


@dataclass(frozen=True)
class TemplateColumnSpec:
    key: str
    header: str
    required: bool
    width: int
    guidance: str
    example: str


TEMPLATE_COLUMNS: Tuple[TemplateColumnSpec, ...] = (
    TemplateColumnSpec("first_name", "First Name *", True, 20, "Required. Lead first name (max 100 chars).", "Priya"),
    TemplateColumnSpec("last_name", "Last Name", False, 18, "Optional last name (max 100 chars).", "Nair"),
    TemplateColumnSpec("phone_1", "Phone 1 *", True, 20, "Required primary phone (5-30 chars, min 5 digits).", "+919000000001"),
    TemplateColumnSpec("phone_2", "Phone 2", False, 18, "Optional alternate phone number.", "+919000000002"),
    TemplateColumnSpec("email", "Email", False, 28, "Optional valid email address.", "sample.lead@example.invalid"),
    TemplateColumnSpec("occupation", "Occupation", False, 22, "Optional: Student, Working Professional, Self-Employed, Housewife, Unemployed.", "Student"),
    TemplateColumnSpec("degree_field", "Degree and Field of Study", False, 28, "For Student leads: degree & specialization in one field.", "B.Tech in Computer Science"),
    TemplateColumnSpec("company_institute", "Univ/Inst or Company", False, 26, "University/Institute (Student) or Company/Business Name.", "Example Institute of Technology"),
    TemplateColumnSpec("role", "Role", False, 20, "Job role for Working Professional / Self-Employed leads.", "Operations Analyst"),
    TemplateColumnSpec("service_type", "Service Type", False, 16, "Optional: Training or Corporate.", "Training"),
    TemplateColumnSpec("course", "Course Name", False, 34, "When Service Type is Training: must match the shared CRM course list.", "Lean Six Sigma Black Belt"),
    TemplateColumnSpec("service_name", "Service Name", False, 28, "When Service Type is Corporate: enter custom corporate service name.", "Enterprise Lean Workshop"),
    TemplateColumnSpec("source_project", "Lead Source", False, 30, "Pick from list or enter custom source (max 100 chars).", "Email marketing & cold email campaigns"),
    TemplateColumnSpec("status", "Initial Status", False, 18, "Defaults to New Leads. Enrolled is disabled in bulk import (requires payment details).", "New Leads"),
    TemplateColumnSpec("next_follow_up", "Next Follow Up (YYYY-MM-DD HH:MM)", False, 30, "Optional follow-up timestamp (UTC or ISO 8601).", "2026-12-30 10:30"),
    TemplateColumnSpec("city", "City", False, 16, "Optional city.", "Bengaluru"),
    TemplateColumnSpec("state", "State", False, 16, "Optional state.", "Karnataka"),
    TemplateColumnSpec("country", "Country", False, 16, "Optional country.", "India"),
    TemplateColumnSpec("address", "Address", False, 32, "Optional street address.", "100 Sample Tech Park"),
    TemplateColumnSpec("postal_code", "Pin", False, 14, "Optional postal / PIN code.", "560001"),
    TemplateColumnSpec("notes", "Notes", False, 34, "Optional initial lead notes.", "Requested syllabus brochure"),
    TemplateColumnSpec("owner_email", "Owner Email (Optional)", False, 28, "Optional active user email; can also be assigned/distributed in CRM import window.", "member@example.invalid"),
)

HEADER_ALIASES: Dict[str, str] = {
    "first name": "first_name",
    "firstname": "first_name",
    "last name": "last_name",
    "lastname": "last_name",
    "phone 1": "phone_1",
    "phone1": "phone_1",
    "primary phone": "phone_1",
    "phone 2": "phone_2",
    "phone2": "phone_2",
    "email": "email",
    "email id": "email",
    "email address": "email",
    "occupation": "occupation",
    "degree and field of study": "degree_field",
    "degree & field of study": "degree_field",
    "degree & field": "degree_field",
    "degree field": "degree_field",
    "univ/inst or company": "company_institute",
    "univ/inst / company": "company_institute",
    "univ/inst": "company_institute",
    "company name": "company_institute",
    "business / company name": "company_institute",
    "company": "company_institute",
    "role": "role",
    "service type": "service_type",
    "course name": "course",
    "course": "course",
    "service name": "service_name",
    "lead source": "source_project",
    "source": "source_project",
    "initial status": "status",
    "status": "status",
    "next follow up": "next_follow_up",
    "next follow-up": "next_follow_up",
    "city": "city",
    "state": "state",
    "country": "country",
    "address": "address",
    "pin": "postal_code",
    "postal code": "postal_code",
    "notes": "notes",
    "owner email": "owner_email",
    "owner": "owner_email",
}


def _normalize_header(raw: object) -> str:
    if raw is None:
        return ""
    txt = str(raw).strip().lower()
    txt = re.sub(r"\([^)]*\)", "", txt)
    txt = txt.replace("*", " ")
    return " ".join(txt.split())


def _digits_only(value: Optional[str]) -> str:
    if not value:
        return ""
    return "".join(ch for ch in value if ch.isdigit())


def _phone_match_keys(value: Optional[str]) -> List[str]:
    digits = _digits_only(value)
    if not digits:
        return []
    keys = [digits]
    stripped = digits.lstrip("0")
    if stripped and stripped != digits and len(stripped) >= 5:
        keys.append(stripped)
    if len(digits) > 10:
        keys.append(digits[-10:])
    return keys


def _cell_to_text(raw: object) -> Optional[str]:
    if raw is None:
        return None
    if isinstance(raw, bool):
        return str(raw)
    if isinstance(raw, int):
        return str(raw)
    if isinstance(raw, float):
        if raw.is_integer():
            return str(int(raw))
        return str(raw).strip()
    if isinstance(raw, datetime):
        return raw.isoformat()
    if isinstance(raw, date):
        return raw.isoformat()
    cleaned = str(raw).strip()
    return cleaned if cleaned else None


def _parse_follow_up_value(raw: object) -> tuple[Optional[datetime], Optional[str]]:
    if raw is None:
        return None, None
    if isinstance(raw, datetime):
        dt = raw if raw.tzinfo is not None else raw.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc), None
    if isinstance(raw, date):
        return datetime(raw.year, raw.month, raw.day, tzinfo=timezone.utc), None

    text = str(raw).strip()
    if not text:
        return None, None
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    for fmt in (None, "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S", "%d-%m-%Y %H:%M", "%Y-%m-%d"):
        try:
            parsed = datetime.fromisoformat(text) if fmt is None else datetime.strptime(text, fmt)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed.astimezone(timezone.utc), None
        except ValueError:
            continue
    return None, "Invalid Next Follow Up date/time. Use YYYY-MM-DD HH:MM or ISO 8601 format."


async def _load_active_users_for_system(
    db: AsyncSession,
    system_id: uuid.UUID,
) -> tuple[Dict[uuid.UUID, Tuple[User, OrganizationMembership]], Dict[str, Tuple[User, OrganizationMembership]]]:
    stmt = (
        select(User, OrganizationMembership)
        .join(OrganizationMembership, OrganizationMembership.user_id == User.id)
        .where(
            OrganizationMembership.organization_id == system_id,
            OrganizationMembership.status == MembershipStatus.ACTIVE.value,
            User.is_active.is_(True),
        )
        .order_by(func.lower(User.name).asc(), User.id.asc())
    )
    res = await db.execute(stmt)
    by_id: Dict[uuid.UUID, Tuple[User, OrganizationMembership]] = {}
    by_email: Dict[str, Tuple[User, OrganizationMembership]] = {}
    for user, membership in res.all():
        by_id[user.id] = (user, membership)
        by_email[user.email.strip().lower()] = (user, membership)
    return by_id, by_email


async def build_bulk_leads_template_bytes(
    db: AsyncSession,
    *,
    system_id: uuid.UUID,
) -> bytes:
    """Build the downloadable .xlsx import template starting from inspire/Bulk-add-leads.xlsx."""
    seeded = await ensure_system_courses_seeded(db, system_id=system_id)
    if seeded:
        await db.commit()

    course_rows = (
        await db.execute(select(Course.name).where(Course.organization_id == system_id))
    ).scalars().all()
    courses = sorted(course_rows, key=lambda s: s.lower())

    source_rows = (
        await db.execute(
            select(Lead.source_project)
            .where(
                Lead.organization_id == system_id,
                Lead.source_project.is_not(None),
                func.length(func.trim(Lead.source_project)) > 0,
            )
            .distinct()
        )
    ).scalars().all()
    source_seen = set()
    sources: List[str] = []
    for raw_src in list(DEFAULT_LEAD_SOURCE_SUGGESTIONS) + list(source_rows):
        clean = raw_src.strip() if raw_src else ""
        if clean and clean.lower() not in source_seen:
            source_seen.add(clean.lower())
            sources.append(clean)

    users_by_id, _ = await _load_active_users_for_system(db, system_id)
    user_emails = [u.email for u, _ in users_by_id.values()]

    if STARTER_WORKBOOK_PATH.exists():
        wb = openpyxl.load_workbook(STARTER_WORKBOOK_PATH)
        ws_leads = wb.active
        ws_leads.title = "Leads"
        for row in ws_leads.iter_rows():
            for cell in row:
                cell.value = None
    else:
        wb = openpyxl.Workbook()
        ws_leads = wb.active
        ws_leads.title = "Leads"

    ws_guide = wb.create_sheet(title="Field Guide & Options")

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    required_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    body_font = Font(name="Arial", size=10, color="111827")
    guide_header_fill = PatternFill(start_color="E2E8F0", end_color="E2E8F0", fill_type="solid")
    guide_header_font = Font(name="Arial", size=10, bold=True, color="0F172A")

    ws_leads.views.sheetView[0].showGridLines = True
    ws_leads.freeze_panes = "A2"
    ws_leads.row_dimensions[1].height = 28

    col_index_by_key: Dict[str, int] = {}
    for idx, spec in enumerate(TEMPLATE_COLUMNS, start=1):
        col_index_by_key[spec.key] = idx
        cell = ws_leads.cell(row=1, column=idx, value=spec.header)
        cell.font = header_font
        cell.fill = required_fill if spec.required else header_fill
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True)
        ws_leads.column_dimensions[get_column_letter(idx)].width = spec.width

    # Format phone & postal columns as Text at column level so Excel keeps leading + and 0s
    for text_key in ("phone_1", "phone_2", "postal_code"):
        ws_leads.column_dimensions[get_column_letter(col_index_by_key[text_key])].number_format = "@"

    # Build Field Guide & Options sheet (Columns A-D = field reference, F-K = validation lists)
    guide_headers = ("Column Heading", "Required?", "Allowed Values & Validation Rules", "Example Format (Do Not Copy Real Clients)")
    ws_guide.freeze_panes = "A2"
    ws_guide.row_dimensions[1].height = 24
    for idx, title in enumerate(guide_headers, start=1):
        c = ws_guide.cell(row=1, column=idx, value=title)
        c.font = guide_header_font
        c.fill = guide_header_fill
        c.alignment = Alignment(horizontal="left", vertical="center")

    for r_idx, spec in enumerate(TEMPLATE_COLUMNS, start=2):
        ws_guide.cell(row=r_idx, column=1, value=spec.header).font = Font(name="Arial", size=10, bold=spec.required)
        ws_guide.cell(row=r_idx, column=2, value="Required" if spec.required else "Optional").font = body_font
        c_guid = ws_guide.cell(row=r_idx, column=3, value=spec.guidance)
        c_guid.font = body_font
        c_guid.alignment = Alignment(wrap_text=True)
        ws_guide.cell(row=r_idx, column=4, value=spec.example).font = body_font

    ws_guide.column_dimensions["A"].width = 32
    ws_guide.column_dimensions["B"].width = 12
    ws_guide.column_dimensions["C"].width = 56
    ws_guide.column_dimensions["D"].width = 32
    ws_guide.column_dimensions["E"].width = 4

    lookup_lists: Tuple[Tuple[int, str, List[str], Optional[str], str], ...] = (
        (6, "Service Types", list(SERVICE_TYPE_OPTIONS), "service_type", "stop"),
        (7, "Occupations", list(OCCUPATION_OPTIONS), "occupation", "stop"),
        (8, "Initial Statuses", list(ALLOWED_BULK_STATUSES), "status", "stop"),
        (9, "Lead Sources", sources, "source_project", "information"),
        (10, "Training Course Catalogue", courses, "course", "stop"),
        (11, "Active User Emails", user_emails, "owner_email", "stop"),
    )

    for col_idx, list_title, values, target_key, err_style in lookup_lists:
        col_letter = get_column_letter(col_idx)
        hdr = ws_guide.cell(row=1, column=col_idx, value=list_title)
        hdr.font = guide_header_font
        hdr.fill = guide_header_fill
        ws_guide.column_dimensions[col_letter].width = 38 if col_idx == 10 else 28

        for item_offset, val in enumerate(values, start=2):
            ws_guide.cell(row=item_offset, column=col_idx, value=val).font = body_font

        if target_key and values:
            last_row = 1 + len(values)
            target_letter = get_column_letter(col_index_by_key[target_key])
            dv = DataValidation(
                type="list",
                formula1=f"='Field Guide & Options'!${col_letter}$2:${col_letter}${last_row}",
                allow_blank=True,
            )
            dv.errorStyle = err_style
            if err_style == "information":
                dv.promptTitle = list_title
                dv.prompt = "Select a suggestion or enter your own value."
            else:
                dv.errorTitle = f"Invalid {list_title}"
                dv.error = "Please select one of the listed CRM values."
            ws_leads.add_data_validation(dv)
            dv.add(f"{target_letter}2:{target_letter}{MAX_BULK_ROWS + 1}")

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


async def _load_existing_duplicate_maps(
    db: AsyncSession,
    system_id: uuid.UUID,
) -> tuple[Dict[str, str], Dict[str, str]]:
    rows = (
        await db.execute(
            select(
                Lead.lead_code,
                Lead.first_name,
                Lead.last_name,
                Lead.phone_1,
                Lead.phone_2,
                Lead.email,
            ).where(Lead.organization_id == system_id)
        )
    ).all()

    phone_map: Dict[str, str] = {}
    email_map: Dict[str, str] = {}
    for lead_code, first_name, last_name, phone_1, phone_2, email in rows:
        full_name = f"{first_name} {last_name}".strip() if last_name else first_name
        label = f"{lead_code or 'Existing lead'} ({full_name})"
        for phone_val in (phone_1, phone_2):
            for key in _phone_match_keys(phone_val):
                phone_map.setdefault(key, label)
        if email and email.strip():
            email_map.setdefault(email.strip().lower(), label)
    return phone_map, email_map


async def preview_bulk_leads_workbook(
    db: AsyncSession,
    *,
    system_id: uuid.UUID,
    filename: str,
    file_bytes: bytes,
) -> BulkImportPreviewResponse:
    """Parse and strictly validate an uploaded Excel workbook without modifying the database."""
    if not file_bytes:
        raise ValueError("Uploaded Excel file is empty.")

    try:
        wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
    except Exception as exc:
        raise ValueError("Unable to read Excel workbook. Upload a valid .xlsx file.") from exc

    try:
        ws = wb["Leads"] if "Leads" in wb.sheetnames else wb.active
        rows_iter = ws.iter_rows(values_only=True)
        try:
            header_row = next(rows_iter)
        except StopIteration as exc:
            raise ValueError("The uploaded worksheet has no header row.") from exc

        col_map: Dict[int, str] = {}
        for idx, raw_hdr in enumerate(header_row):
            norm_hdr = _normalize_header(raw_hdr)
            mapped_key = HEADER_ALIASES.get(norm_hdr)
            if mapped_key and mapped_key not in col_map.values():
                col_map[idx] = mapped_key

        present_keys = set(col_map.values())
        if "first_name" not in present_keys or "phone_1" not in present_keys:
            raise ValueError(
                "Missing required header columns: 'First Name *' and 'Phone 1 *'. Download the latest Excel template and try again."
            )

        raw_records: List[Tuple[int, Dict[str, object]]] = []
        for excel_row_num, values in enumerate(rows_iter, start=2):
            if not any(v is not None and str(v).strip() != "" for v in values):
                continue
            row_dict: Dict[str, object] = {}
            for idx, key in col_map.items():
                if idx < len(values):
                    row_dict[key] = values[idx]
            raw_records.append((excel_row_num, row_dict))
            if len(raw_records) > MAX_BULK_ROWS:
                raise ValueError(
                    f"Upload contains more than {MAX_BULK_ROWS} leads. Split the file into batches of {MAX_BULK_ROWS} rows or fewer."
                )
    finally:
        wb.close()

    if not raw_records:
        raise ValueError("No lead rows found under the header row.")

    await ensure_system_courses_seeded(db, system_id=system_id)
    course_rows = (
        await db.execute(
            select(Course.normalized_name, Course.name).where(Course.organization_id == system_id)
        )
    ).all()
    course_map = {norm: name for norm, name in course_rows}

    _, users_by_email = await _load_active_users_for_system(db, system_id)
    db_phones, db_emails = await _load_existing_duplicate_maps(db, system_id)

    occ_map = {o.value.lower(): o.value for o in LeadOccupation}
    status_map = {s.value.lower(): s.value for s in LeadStatus}
    service_type_map = {s.lower(): s for s in SERVICE_TYPE_OPTIONS}

    seen_batch_phones: Dict[str, int] = {}
    seen_batch_emails: Dict[str, int] = {}
    parsed_rows: List[BulkLeadParsedRowResponse] = []

    for row_number, raw in raw_records:
        errors: List[str] = []

        first_name = _cell_to_text(raw.get("first_name"))
        last_name = _cell_to_text(raw.get("last_name"))
        phone_1_raw = _cell_to_text(raw.get("phone_1"))
        phone_2_raw = _cell_to_text(raw.get("phone_2"))
        email_raw = _cell_to_text(raw.get("email"))
        occupation_raw = _cell_to_text(raw.get("occupation"))
        degree_field = _cell_to_text(raw.get("degree_field"))
        company_institute = _cell_to_text(raw.get("company_institute"))
        role = _cell_to_text(raw.get("role"))
        service_type_raw = _cell_to_text(raw.get("service_type"))
        course_raw = _cell_to_text(raw.get("course"))
        service_name = _cell_to_text(raw.get("service_name"))
        source_project = _cell_to_text(raw.get("source_project"))
        status_raw = _cell_to_text(raw.get("status"))
        city = _cell_to_text(raw.get("city"))
        state = _cell_to_text(raw.get("state"))
        country = _cell_to_text(raw.get("country"))
        address = _cell_to_text(raw.get("address"))
        postal_code = _cell_to_text(raw.get("postal_code"))
        notes = _cell_to_text(raw.get("notes"))
        owner_email_raw = _cell_to_text(raw.get("owner_email"))

        if not first_name:
            errors.append("First Name is required.")
        elif len(first_name) > 100:
            errors.append("First Name exceeds 100 characters.")

        if last_name and len(last_name) > 100:
            errors.append("Last Name exceeds 100 characters.")

        phone_1: Optional[str] = None
        if not phone_1_raw:
            errors.append("Phone 1 is required.")
        else:
            try:
                phone_1 = validate_phone_number(phone_1_raw)
            except ValueError as exc:
                errors.append(f"Phone 1: {exc}")

        phone_2: Optional[str] = None
        if phone_2_raw:
            try:
                phone_2 = validate_phone_number(phone_2_raw)
            except ValueError as exc:
                errors.append(f"Phone 2: {exc}")

        email: Optional[str] = None
        if email_raw:
            try:
                email = str(_EmailCheckModel(email=email_raw).email).lower().strip()
            except ValidationError:
                errors.append("Email is not a valid email address.")

        occupation: Optional[str] = None
        if occupation_raw:
            matched_occ = occ_map.get(occupation_raw.strip().lower())
            if matched_occ is None:
                errors.append(
                    f"Invalid Occupation '{occupation_raw}'. Allowed: {', '.join(OCCUPATION_OPTIONS)}."
                )
            else:
                occupation = matched_occ

        if degree_field and len(degree_field) > 200:
            errors.append("Degree and Field of Study exceeds 200 characters.")
        if company_institute and len(company_institute) > 255:
            errors.append("Univ/Inst or Company exceeds 255 characters.")
        if role and len(role) > 120:
            errors.append("Role exceeds 120 characters.")

        service_type: Optional[str] = None
        if service_type_raw:
            matched_st = service_type_map.get(service_type_raw.strip().lower())
            if matched_st is None:
                errors.append(
                    f"Invalid Service Type '{service_type_raw}'. Allowed: Training or Corporate."
                )
            else:
                service_type = matched_st

        course: Optional[str] = None
        if course_raw:
            if service_type == "Corporate":
                errors.append("Course Name cannot be set when Service Type is Corporate.")
            elif len(course_raw) > 100:
                errors.append("Course Name exceeds 100 characters.")
            else:
                _, norm_course = normalize_course_name(course_raw)
                canonical_course = course_map.get(norm_course)
                if canonical_course is None:
                    errors.append(
                        f"Course '{course_raw}' is not in the shared CRM course list. Add it via Course Name first or pick a listed course."
                    )
                else:
                    course = canonical_course

        if service_name:
            if service_type == "Training":
                errors.append("Service Name applies only when Service Type is Corporate.")
            elif len(service_name) > 120:
                errors.append("Service Name exceeds 120 characters.")

        if source_project and len(source_project) > 100:
            errors.append("Lead Source exceeds 100 characters.")

        status_val = LeadStatus.NEW_LEADS.value
        if status_raw:
            matched_status = status_map.get(status_raw.strip().lower())
            if matched_status is None:
                errors.append(
                    f"Invalid Initial Status '{status_raw}'. Allowed: {', '.join(ALLOWED_BULK_STATUSES)}."
                )
            elif matched_status == LeadStatus.ENROLLED.value:
                errors.append(
                    "Initial Status cannot be 'Enrolled' in bulk import because Enrolled requires payment tracking details."
                )
            else:
                status_val = matched_status

        follow_up_dt, follow_up_err = _parse_follow_up_value(raw.get("next_follow_up"))
        if follow_up_err:
            errors.append(follow_up_err)

        for label, val, limit in (
            ("City", city, 100),
            ("State", state, 100),
            ("Country", country, 100),
            ("Address", address, 2000),
            ("Pin", postal_code, 20),
            ("Notes", notes, 5000),
        ):
            if val and len(val) > limit:
                errors.append(f"{label} exceeds {limit} characters.")

        suggested_owner_id: Optional[uuid.UUID] = None
        if owner_email_raw:
            owner_match = users_by_email.get(owner_email_raw.strip().lower())
            if owner_match is None:
                errors.append(
                    f"Owner '{owner_email_raw}' is inactive, suspended, or does not exist in this CRM system."
                )
            else:
                suggested_owner_id = owner_match[0].id

        # Duplicate detection (existing DB + in-file batch)
        if phone_1:
            p1_keys = _phone_match_keys(phone_1)
            db_hit = next((db_phones[k] for k in p1_keys if k in db_phones), None)
            batch_hit = next((seen_batch_phones[k] for k in p1_keys if k in seen_batch_phones), None)
            if db_hit:
                errors.append(f"Duplicate Phone 1 matches existing lead {db_hit}.")
            elif batch_hit is not None:
                errors.append(
                    f"Duplicate Phone 1 within workbook (also appears on row {batch_hit})."
                )
            else:
                for k in p1_keys:
                    seen_batch_phones[k] = row_number

        if phone_2:
            p2_keys = _phone_match_keys(phone_2)
            db_hit_2 = next((db_phones[k] for k in p2_keys if k in db_phones), None)
            if db_hit_2:
                errors.append(f"Duplicate Phone 2 matches existing lead {db_hit_2}.")

        if email:
            if email in db_emails:
                errors.append(f"Duplicate Email matches existing lead {db_emails[email]}.")
            elif email in seen_batch_emails:
                errors.append(
                    f"Duplicate Email within workbook (also appears on row {seen_batch_emails[email]})."
                )
            else:
                seen_batch_emails[email] = row_number

        parsed_rows.append(
            BulkLeadParsedRowResponse(
                row_number=row_number,
                first_name=first_name,
                last_name=last_name,
                phone_1=phone_1 or phone_1_raw,
                phone_2=phone_2 or phone_2_raw,
                email=email or email_raw,
                occupation=occupation or occupation_raw,
                degree_field=degree_field,
                company_institute=company_institute,
                role=role,
                service_type=service_type or service_type_raw,
                course=course or course_raw,
                service_name=service_name,
                source_project=source_project,
                status=status_val,
                next_follow_up=follow_up_dt,
                city=city,
                state=state,
                country=country,
                address=address,
                postal_code=postal_code,
                notes=notes,
                suggested_owner_id=suggested_owner_id,
                suggested_owner_email=owner_email_raw,
                is_valid=len(errors) == 0,
                errors=errors,
            )
        )

    valid_count = sum(1 for r in parsed_rows if r.is_valid)
    error_count = len(parsed_rows) - valid_count

    return BulkImportPreviewResponse(
        filename=filename,
        total_rows=len(parsed_rows),
        valid_count=valid_count,
        error_count=error_count,
        can_import=(error_count == 0 and valid_count > 0),
        policy_note=(
            "All rows must pass validation before importing. No leads have been imported yet—fix the flagged rows in Excel and upload again."
            if error_count > 0
            else "All rows passed validation. Review owner and shared Edit/View access below before confirming import."
        ),
        rows=parsed_rows,
    )


async def commit_bulk_leads(
    db: AsyncSession,
    *,
    system_id: uuid.UUID,
    actor: User,
    payload: BulkImportCommitRequest,
) -> BulkImportCommitResponse:
    """Re-validate reviewed rows, enforce permissions/uniqueness, and atomically import leads."""
    from app.api.v1.leads import _resolve_initial_lead_service_name, generate_next_lead_code

    users_by_id, _ = await _load_active_users_for_system(db, system_id)
    await ensure_system_courses_seeded(db, system_id=system_id)
    course_rows = (
        await db.execute(
            select(Course.normalized_name, Course.name).where(Course.organization_id == system_id)
        )
    ).all()
    course_map = {norm: name for norm, name in course_rows}

    occ_map = {o.value.lower(): o.value for o in LeadOccupation}
    status_map = {s.value.lower(): s.value for s in LeadStatus}
    service_type_map = {s.lower(): s for s in SERVICE_TYPE_OPTIONS}

    db_phones, db_emails = await _load_existing_duplicate_maps(db, system_id)
    seen_batch_phones: Dict[str, int] = {}
    seen_batch_emails: Dict[str, int] = {}
    row_errors: List[str] = []

    prepared: List[dict] = []
    for item in payload.rows:
        r_errs: List[str] = []

        if item.owner_id not in users_by_id:
            r_errs.append(f"Row {item.row_number}: Selected owner is inactive or not in this system.")

        try:
            phone_1 = validate_phone_number(item.phone_1)
        except ValueError as exc:
            phone_1 = item.phone_1
            r_errs.append(f"Row {item.row_number}: Phone 1 - {exc}")

        phone_2: Optional[str] = None
        if item.phone_2:
            try:
                phone_2 = validate_phone_number(item.phone_2)
            except ValueError as exc:
                r_errs.append(f"Row {item.row_number}: Phone 2 - {exc}")

        email: Optional[str] = None
        if item.email:
            try:
                email = str(_EmailCheckModel(email=item.email).email).lower().strip()
            except ValidationError:
                r_errs.append(f"Row {item.row_number}: Invalid email address.")

        occupation: Optional[str] = None
        if item.occupation:
            occupation = occ_map.get(item.occupation.strip().lower())
            if occupation is None:
                r_errs.append(f"Row {item.row_number}: Invalid occupation '{item.occupation}'.")

        service_type: Optional[str] = None
        if item.service_type:
            service_type = service_type_map.get(item.service_type.strip().lower())
            if service_type is None:
                r_errs.append(f"Row {item.row_number}: Service Type must be Training or Corporate.")

        course: Optional[str] = None
        if item.course:
            if service_type == "Corporate":
                r_errs.append(f"Row {item.row_number}: Course Name cannot be set for Corporate leads.")
            else:
                _, norm_c = normalize_course_name(item.course)
                course = course_map.get(norm_c)
                if course is None:
                    r_errs.append(f"Row {item.row_number}: Course '{item.course}' is not in the shared catalogue.")

        if item.service_name and service_type == "Training":
            r_errs.append(f"Row {item.row_number}: Service Name applies only to Corporate leads.")

        status_val = status_map.get(item.status.strip().lower())
        if status_val is None or status_val == LeadStatus.ENROLLED.value:
            r_errs.append(f"Row {item.row_number}: Invalid status '{item.status}'.")

        follow_up = item.next_follow_up
        if follow_up is not None:
            if follow_up.tzinfo is None:
                follow_up = follow_up.replace(tzinfo=timezone.utc)
            else:
                follow_up = follow_up.astimezone(timezone.utc)

        p1_keys = _phone_match_keys(phone_1)
        if p1_keys:
            db_hit = next((db_phones[k] for k in p1_keys if k in db_phones), None)
            batch_hit = next((seen_batch_phones[k] for k in p1_keys if k in seen_batch_phones), None)
            if db_hit:
                r_errs.append(f"Row {item.row_number}: Duplicate Phone 1 matches existing lead {db_hit}.")
            elif batch_hit is not None:
                r_errs.append(f"Row {item.row_number}: Duplicate Phone 1 matches row {batch_hit}.")
            else:
                for k in p1_keys:
                    seen_batch_phones[k] = item.row_number

        if phone_2:
            p2_keys = _phone_match_keys(phone_2)
            db_hit_2 = next((db_phones[k] for k in p2_keys if k in db_phones), None)
            if db_hit_2:
                r_errs.append(f"Row {item.row_number}: Duplicate Phone 2 matches existing lead {db_hit_2}.")

        if email:
            if email in db_emails:
                r_errs.append(f"Row {item.row_number}: Duplicate Email matches existing lead {db_emails[email]}.")
            elif email in seen_batch_emails:
                r_errs.append(f"Row {item.row_number}: Duplicate Email matches row {seen_batch_emails[email]}.")
            else:
                seen_batch_emails[email] = item.row_number

        # Validate shared access grants cleanly (unique active users != owner_id)
        deduped_grants: Dict[uuid.UUID, LeadPermission] = {}
        for grant in item.shared_access:
            if grant.user_id not in users_by_id:
                r_errs.append(f"Row {item.row_number}: Shared user is inactive or not in this system.")
                continue
            if grant.user_id == item.owner_id:
                # Owner already has ownership; never create redundant LeadAccess rows
                continue
            deduped_grants[grant.user_id] = grant.permission

        if r_errs:
            row_errors.extend(r_errs)
            continue

        prepared.append(
            {
                "item": item,
                "phone_1": phone_1,
                "phone_2": phone_2,
                "email": email,
                "occupation": occupation,
                "service_type": service_type,
                "course": course,
                "status_val": status_val or LeadStatus.NEW_LEADS.value,
                "follow_up": follow_up,
                "grants": deduped_grants,
            }
        )

    if row_errors:
        raise ValueError(" | ".join(row_errors[:8]))

    now = datetime.now(timezone.utc)
    next_min_seq = 1
    summaries: List[BulkImportedLeadSummary] = []

    for entry in prepared:
        item = entry["item"]
        lead_code, assigned_seq = await generate_next_lead_code(
            db, system_id, min_sequence=next_min_seq
        )
        next_min_seq = assigned_seq + 1

        lead = Lead(
            lead_code=lead_code,
            organization_id=system_id,
            owner_id=item.owner_id,
            created_by_id=actor.id,
            updated_by_id=actor.id,
            first_name=item.first_name,
            last_name=item.last_name,
            phone_1=entry["phone_1"],
            phone_2=entry["phone_2"],
            email=entry["email"],
            occupation=entry["occupation"],
            degree_field=item.degree_field,
            company_institute=item.company_institute,
            role=item.role,
            service_type=entry["service_type"],
            course=entry["course"],
            service_name=item.service_name,
            source_project=item.source_project,
            status=entry["status_val"],
            next_follow_up=entry["follow_up"],
            city=item.city,
            state=item.state,
            country=item.country,
            address=item.address,
            postal_code=item.postal_code,
            notes=item.notes,
            created_at=now,
            updated_at=now,
        )
        db.add(lead)
        await db.flush()

        initial_service_name = _resolve_initial_lead_service_name(
            lead.service_type, lead.course, lead.service_name
        )
        if initial_service_name:
            db.add(
                LeadService(
                    organization_id=system_id,
                    lead_id=lead.id,
                    service_name=initial_service_name,
                    added_by_id=actor.id,
                    created_at=now,
                )
            )

        owner_user = users_by_id[item.owner_id][0]
        db.add(
            LeadActivity(
                lead_id=lead.id,
                actor_id=actor.id,
                activity_type="lead_created",
                description=f"Lead '{lead.first_name}' created via bulk Excel import (assigned to {owner_user.name})",
                activity_metadata={
                    "source": "bulk_import",
                    "lead_code": lead.lead_code,
                    "owner_id": str(item.owner_id),
                },
                created_at=now,
            )
        )

        lead_label = format_lead_label(lead)
        if item.owner_id != actor.id:
            await enqueue_notifications(
                db,
                system_id=system_id,
                recipient_user_ids=[item.owner_id],
                event_type="lead_assigned",
                title="Lead assigned to you",
                message=f"{actor.name} assigned {lead_label} to you.",
                actor_id=actor.id,
                lead_id=lead.id,
                lead_code=lead.lead_code,
            )

        grants: Dict[uuid.UUID, LeadPermission] = entry["grants"]
        for grant_user_id, perm in grants.items():
            grant_user = users_by_id[grant_user_id][0]
            db.add(
                LeadAccess(
                    lead_id=lead.id,
                    user_id=grant_user_id,
                    permission=perm.value,
                    granted_by_id=actor.id,
                    created_at=now,
                )
            )
            db.add(
                LeadActivity(
                    lead_id=lead.id,
                    actor_id=actor.id,
                    activity_type="lead_access_granted",
                    description=f"Granted {perm.value} access to {grant_user.name} during bulk import",
                    activity_metadata={
                        "user_id": str(grant_user_id),
                        "permission": perm.value,
                        "source": "bulk_import",
                    },
                    created_at=now,
                )
            )
            if grant_user_id != actor.id:
                await enqueue_notifications(
                    db,
                    system_id=system_id,
                    recipient_user_ids=[grant_user_id],
                    event_type="lead_shared",
                    title="Lead shared with you",
                    message=f"{actor.name} shared {lead_label} with you ({perm.value} access).",
                    actor_id=actor.id,
                    lead_id=lead.id,
                    lead_code=lead.lead_code,
                )

        full_name = f"{lead.first_name} {lead.last_name}".strip() if lead.last_name else lead.first_name
        summaries.append(
            BulkImportedLeadSummary(
                id=lead.id,
                lead_code=lead.lead_code,
                full_name=full_name,
                owner_id=lead.owner_id,
                owner_name=owner_user.name,
                shared_count=len(grants),
            )
        )

    await db.commit()
    return BulkImportCommitResponse(imported_count=len(summaries), leads=summaries)
