"""Corporate-grade ReportLab PDF Management Report generator for TrackEdge ERP."""
from __future__ import annotations

import io
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple
from xml.sax.saxutils import escape

from reportlab.graphics.charts.barcharts import HorizontalBarChart, VerticalBarChart
from reportlab.graphics.charts.piecharts import Pie
from reportlab.graphics.shapes import Drawing, String
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (
    Image as RLImage,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.crm import OrganizationMembership, User
from app.schemas.dashboard import (
    AnalyticsBreakdownItem,
    DashboardAnalyticsResponse,
    ManagementReportPdfRequest,
    ManagementReportType,
)
from app.services.analytics import (
    _ensure_utc,
    _filter_leads,
    _lead_display_name,
    _lead_has_payment_record,
    _lead_payment_decimals,
    _load_scoped_base,
    _round_money,
    _safe_zoneinfo,
    build_dashboard_analytics,
    resolve_date_bounds,
)

logger = logging.getLogger(__name__)

REPORT_TYPE_LABELS: Dict[ManagementReportType, str] = {
    "complete": "Complete Management Report",
    "executive": "Executive Summary",
    "lead_analytics": "Lead Analytics Report",
    "lead_source": "Lead Source Report",
    "course_service": "Course & Service Report",
    "follow_up": "Follow-Up Operations Report",
    "team_performance": "Team Performance Report",
    "financial": "Financial Overview Report",
    "custom": "Custom Management Report",
}

STATUS_HEX_MAP: Dict[str, str] = {
    "New Leads": "#BE185D",
    "Call Back": "#D97706",
    "Interested": "#0D9488",
    "Prospects": "#7C3AED",
    "Enrolled": "#059669",
    "Not Interested": "#64748B",
    "Wrong Number": "#DC2626",
}

_FONT_REG_CACHE: Optional[Tuple[str, str, bool]] = None


def _resolve_report_fonts() -> Tuple[str, str, bool]:
    """Register Unicode TTF fonts when present so Indian Rupee symbol renders cleanly."""
    global _FONT_REG_CACHE
    if _FONT_REG_CACHE is not None:
        return _FONT_REG_CACHE

    candidates: List[Tuple[str, str]] = [
        (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\segoeuib.ttf"),
        (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
        ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
        ("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
    ]
    for reg_path_str, bold_path_str in candidates:
        reg_p = Path(reg_path_str)
        if not reg_p.exists():
            continue
        try:
            reg_name = "TrackEdgeSans"
            bold_name = "TrackEdgeSans-Bold"
            ttf_reg = TTFont(reg_name, str(reg_p))
            has_rupee = 0x20B9 in ttf_reg.face.charToGlyph
            if not has_rupee:
                continue
            pdfmetrics.registerFont(ttf_reg)
            bold_p = Path(bold_path_str)
            if bold_p.exists():
                pdfmetrics.registerFont(TTFont(bold_name, str(bold_p)))
            else:
                bold_name = reg_name
            pdfmetrics.registerFontFamily(reg_name, normal=reg_name, bold=bold_name)
            _FONT_REG_CACHE = (reg_name, bold_name, True)
            return _FONT_REG_CACHE
        except Exception:
            continue

    _FONT_REG_CACHE = ("Helvetica", "Helvetica-Bold", False)
    return _FONT_REG_CACHE


def _resolve_logo_path() -> Optional[Path]:
    root = Path(__file__).resolve().parents[3]
    for rel in (
        root / "frontend" / "src" / "assets" / "trackedge-logo.png",
        root / "LOGO" / "TrackEdge Logo.png",
    ):
        if rel.exists():
            return rel
    return None


def format_indian_number(value: float, decimals: int = 0) -> str:
    """Format a number using Indian comma grouping (e.g. 1,45,235)."""
    sign = "-" if value < 0 else ""
    abs_val = abs(value)
    if decimals > 0:
        formatted = f"{abs_val:.{decimals}f}"
        int_part, frac_part = formatted.split(".")
        frac_suffix = f".{frac_part}".rstrip("0").rstrip(".") if "." in formatted else ""
    else:
        int_part = str(int(round(abs_val)))
        frac_suffix = ""

    if len(int_part) <= 3:
        grouped = int_part
    else:
        last3 = int_part[-3:]
        rest = int_part[:-3]
        pairs: List[str] = []
        while len(rest) > 2:
            pairs.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            pairs.insert(0, rest)
        grouped = ",".join(pairs + [last3])
    return f"{sign}{grouped}{frac_suffix}"


def format_inr_pdf(amount: Optional[float], has_rupee_glyph: bool) -> str:
    if amount is None:
        return "—"
    prefix = "₹" if has_rupee_glyph else "INR "
    is_whole = abs(amount - round(amount)) < 1e-6
    return f"{prefix}{format_indian_number(amount, decimals=0 if is_whole else 2)}"


def _p(text: Any, style: ParagraphStyle) -> Paragraph:
    raw = str(text if text is not None else "—").strip() or "—"
    return Paragraph(escape(raw).replace("\n", "<br/>"), style)


def _format_rate(rate: Optional[float]) -> str:
    if rate is None:
        return "Unavailable"
    return f"{rate:.1f}%"


def _safe_label(text: str, max_len: int = 26) -> str:
    clean = re.sub(r"\s+", " ", text or "").strip()
    if len(clean) <= max_len:
        return clean
    return clean[: max_len - 1] + "…"


class _ManagementReportCanvas(rl_canvas.Canvas):
    """Canvas adding crisp corporate page footer with confidential notice and Page X of Y."""

    def __init__(self, *args: Any, generated_label: str = "", font_regular: str = "Helvetica", **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_states: List[dict] = []
        self._generated_label = generated_label
        self._font_regular = font_regular

    def showPage(self) -> None:
        self._saved_states.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._saved_states)
        for st in self._saved_states:
            self.__dict__.update(st)
            self._draw_footer(total)
            super().showPage()
        super().save()

    def _draw_footer(self, total_pages: int) -> None:
        page_w, _ = self._pagesize
        self.saveState()
        self.setStrokeColor(colors.HexColor("#CBD5E1"))
        self.setLineWidth(0.5)
        self.line(14 * mm, 13 * mm, page_w - 14 * mm, 13 * mm)
        self.setFont(self._font_regular, 7.5)
        self.setFillColor(colors.HexColor("#475569"))
        self.drawString(
            14 * mm,
            8.5 * mm,
            f"TrackEdge ERP — Confidential Management Report  |  Generated {self._generated_label}",
        )
        self.drawRightString(
            page_w - 14 * mm,
            8.5 * mm,
            f"Page {self._pageNumber} of {total_pages}",
        )
        self.restoreState()


def _build_trend_drawing(analytics: DashboardAnalyticsResponse, font_regular: str) -> Drawing:
    pts = analytics.growth_trend.series[-18:]  # Keep vector chart crisp on A4 width
    drawing = Drawing(495, 145)
    if not pts:
        drawing.add(String(12, 70, "No lead creation trend points for selected filters.", fontName=font_regular, fontSize=8.5, fillColor=colors.HexColor("#64748B")))
        return drawing

    chart = VerticalBarChart()
    chart.x = 34
    chart.y = 26
    chart.width = 445
    chart.height = 104

    created_vals = [float(p.leads_created) for p in pts]
    if analytics.growth_trend.enrolment_series_available:
        enr_vals = [float(p.recorded_enrolments or 0) for p in pts]
        chart.data = [created_vals, enr_vals]
        chart.bars[1].fillColor = colors.HexColor("#059669")
        chart.bars[1].strokeColor = colors.HexColor("#059669")
    else:
        chart.data = [created_vals]

    chart.bars[0].fillColor = colors.HexColor("#0A66FF")
    chart.bars[0].strokeColor = colors.HexColor("#0A66FF")
    chart.valueAxis.valueMin = 0
    max_v = max([v for row in chart.data for v in row] + [1.0])
    chart.valueAxis.valueMax = max(2.0, max_v * 1.15)
    chart.valueAxis.labels.fontName = font_regular
    chart.valueAxis.labels.fontSize = 7
    chart.valueAxis.strokeColor = colors.HexColor("#94A3B8")
    chart.valueAxis.gridStrokeColor = colors.HexColor("#E2E8F0")
    chart.valueAxis.visibleGrid = 1

    stride = max(1, len(pts) // 8)
    chart.categoryAxis.categoryNames = [
        p.label if (i % stride == 0 or i == len(pts) - 1) else ""
        for i, p in enumerate(pts)
    ]
    chart.categoryAxis.labels.fontName = font_regular
    chart.categoryAxis.labels.fontSize = 6.8
    chart.categoryAxis.labels.boxAnchor = "n"
    chart.categoryAxis.strokeColor = colors.HexColor("#94A3B8")
    drawing.add(chart)
    return drawing


def _build_status_pie_drawing(items: Sequence[AnalyticsBreakdownItem], font_regular: str) -> Drawing:
    drawing = Drawing(210, 145)
    non_zero = [i for i in items if i.total_leads > 0]
    if not non_zero:
        drawing.add(String(18, 70, "No matching status data.", fontName=font_regular, fontSize=8.5, fillColor=colors.HexColor("#64748B")))
        return drawing

    pie = Pie()
    pie.x = 42
    pie.y = 18
    pie.width = 112
    pie.height = 112
    pie.data = [float(i.total_leads) for i in non_zero]
    pie.labels = [f"{int(round(i.pct_of_leads or 0))}%" if (i.pct_of_leads or 0) >= 6 else "" for i in non_zero]
    pie.slices.strokeWidth = 0.7
    pie.slices.strokeColor = colors.white
    pie.slices.fontName = font_regular
    pie.slices.fontSize = 7.5
    for idx, item in enumerate(non_zero):
        pie.slices[idx].fillColor = colors.HexColor(STATUS_HEX_MAP.get(item.label, "#64748B"))
    drawing.add(pie)
    return drawing


def _build_horizontal_bar_drawing(
    items: Sequence[Tuple[str, int]],
    bar_hex: str,
    font_regular: str,
) -> Drawing:
    drawing = Drawing(495, 132)
    top = list(items[:6])
    if not top or all(v == 0 for _, v in top):
        drawing.add(String(12, 65, "No non-zero records to chart.", fontName=font_regular, fontSize=8.5, fillColor=colors.HexColor("#64748B")))
        return drawing

    top_rev = list(reversed(top))
    chart = HorizontalBarChart()
    chart.x = 148
    chart.y = 18
    chart.width = 330
    chart.height = 102
    chart.data = [[float(v) for _, v in top_rev]]
    chart.bars[0].fillColor = colors.HexColor(bar_hex)
    chart.bars[0].strokeColor = colors.HexColor(bar_hex)
    chart.valueAxis.valueMin = 0
    chart.valueAxis.valueMax = max(2.0, max(v for _, v in top_rev) * 1.15)
    chart.valueAxis.labels.fontName = font_regular
    chart.valueAxis.labels.fontSize = 7
    chart.valueAxis.gridStrokeColor = colors.HexColor("#E2E8F0")
    chart.valueAxis.visibleGrid = 1
    chart.categoryAxis.categoryNames = [_safe_label(lbl, 25) for lbl, _ in top_rev]
    chart.categoryAxis.labels.fontName = font_regular
    chart.categoryAxis.labels.fontSize = 7.2
    drawing.add(chart)
    return drawing


def _build_corporate_table(
    data_rows: List[List[Any]],
    col_widths: List[float],
    right_align_cols: Sequence[int] = (),
    repeat_rows: int = 1,
) -> Table:
    tbl = Table(data_rows, colWidths=col_widths, repeatRows=repeat_rows)
    cmds: List[Any] = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F172A")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]
    for c_idx in right_align_cols:
        cmds.append(("ALIGN", (c_idx, 0), (c_idx, -1), "RIGHT"))
    tbl.setStyle(TableStyle(cmds))
    return tbl


def build_management_report_filename(analytics: DashboardAnalyticsResponse) -> str:
    if analytics.resolved_start_date and analytics.resolved_end_date:
        return f"TrackEdge-Management-Report-{analytics.resolved_start_date}-to-{analytics.resolved_end_date}.pdf"
    stamp = analytics.generated_at[:10]
    return f"TrackEdge-Management-Report-All-Time-{stamp}.pdf"


async def generate_management_report_pdf(
    db: AsyncSession,
    *,
    system_id: uuid.UUID,
    actor: User,
    membership: OrganizationMembership,
    request: ManagementReportPdfRequest,
) -> Tuple[bytes, str, DashboardAnalyticsResponse]:
    """Generate a corporate A4 selectable-text PDF management report for an administrator."""
    now_utc = datetime.now(timezone.utc)
    analytics = await build_dashboard_analytics(
        db,
        system_id=system_id,
        current_user=actor,
        membership=membership,
        filters=request.filters,
        now_utc=now_utc,
    )

    sections = set(request.sections)
    font_reg, font_bold, has_rupee = _resolve_report_fonts()

    detailed_rows_data: List[Dict[str, str]] = []
    if "detailed_leads" in sections:
        tz, _ = _safe_zoneinfo(request.filters.timezone)
        s_utc, e_utc, _, _, _ = resolve_date_bounds(
            preset=request.filters.date_preset,
            start_date=request.filters.start_date,
            end_date=request.filters.end_date,
            tz=tz,
            now_utc=now_utc,
        )
        all_leads, _, svcs_by_lead, cat_norm, users_map = await _load_scoped_base(
            db,
            system_id=system_id,
            user=actor,
            is_admin=True,
        )
        matched_leads = _filter_leads(
            all_leads,
            services_by_lead=svcs_by_lead,
            catalog_normalized=cat_norm,
            filters=request.filters,
            start_utc=s_utc,
            end_utc_exclusive=e_utc,
            now_utc=now_utc,
            tz=tz,
            apply_date_bounds=True,
        )
        for lead in matched_leads:
            owner_meta = users_map.get(lead.owner_id)
            paid_txt = "—"
            if _lead_has_payment_record(lead):
                _, l_paid, l_rem = _lead_payment_decimals(lead)
                paid_txt = f"{format_inr_pdf(_round_money(l_paid), has_rupee)} / {format_inr_pdf(_round_money(l_rem), has_rupee)} rem."
            course_or_svc = (lead.course or lead.service_name or (lead.service_type or "—")).strip()
            detailed_rows_data.append({
                "lead_code": lead.lead_code,
                "name": _lead_display_name(lead),
                "phone": lead.phone_1,
                "status": lead.status,
                "owner": owner_meta[0] if owner_meta else "Unknown",
                "course": course_or_svc,
                "payment": paid_txt,
                "created": _ensure_utc(lead.created_at).astimezone(tz).strftime("%Y-%m-%d"),
            })

    # Setup A4 document
    buf = io.BytesIO()
    report_title = REPORT_TYPE_LABELS.get(request.report_type, "Management Report")
    local_tz, resolved_tz = _safe_zoneinfo(analytics.timezone)
    generated_str = _ensure_utc(now_utc).astimezone(local_tz).strftime("%d %b %Y, %I:%M %p")

    doc = SimpleDocTemplate(
        buf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=14 * mm,
        bottomMargin=18 * mm,
        title=f"TrackEdge ERP — {report_title}",
        author=actor.name,
    )
    usable_w = A4[0] - 28 * mm  # ~182mm = ~515pt

    base = getSampleStyleSheet()
    title_st = ParagraphStyle("RepTitle", parent=base["Heading1"], fontName=font_bold, fontSize=16, leading=20, textColor=colors.HexColor("#0F172A"), spaceAfter=2)
    subtitle_st = ParagraphStyle("RepSub", parent=base["Normal"], fontName=font_reg, fontSize=8.5, leading=11.5, textColor=colors.HexColor("#475569"))
    sec_st = ParagraphStyle("RepSec", parent=base["Heading2"], fontName=font_bold, fontSize=11, leading=14, textColor=colors.HexColor("#0F172A"), spaceBefore=10, spaceAfter=4)
    note_st = ParagraphStyle("RepNote", parent=base["Normal"], fontName=font_reg, fontSize=7.8, leading=10.5, textColor=colors.HexColor("#64748B"))
    th_st = ParagraphStyle("RepTH", parent=base["Normal"], fontName=font_bold, fontSize=7.8, leading=10, textColor=colors.white)
    th_r_st = ParagraphStyle("RepTHR", parent=th_st, alignment=TA_RIGHT)
    td_st = ParagraphStyle("RepTD", parent=base["Normal"], fontName=font_reg, fontSize=7.8, leading=10.2, textColor=colors.HexColor("#0F172A"))
    td_r_st = ParagraphStyle("RepTDR", parent=td_st, alignment=TA_RIGHT)
    kpi_lbl_st = ParagraphStyle("KpiLbl", parent=base["Normal"], fontName=font_reg, fontSize=7.5, leading=9.5, textColor=colors.HexColor("#475569"))
    kpi_val_st = ParagraphStyle("KpiVal", parent=base["Normal"], fontName=font_bold, fontSize=13, leading=16, textColor=colors.HexColor("#0F172A"))

    story: List[Any] = []

    # Header with TrackEdge Logo
    logo_path = _resolve_logo_path()
    title_block: List[Any] = [
        _p(f"TrackEdge ERP — {report_title}", title_st),
        _p(
            f"Generated: {generated_str} ({resolved_tz})  |  Generated By: {actor.name} ({actor.email})  |  Matching Leads: {analytics.kpis.total_leads}",
            subtitle_st,
        ),
    ]
    if logo_path is not None:
        try:
            logo_img = RLImage(str(logo_path), width=32 * mm, height=9.5 * mm, kind="proportional")
            hdr_tbl = Table([[logo_img, title_block]], colWidths=[36 * mm, usable_w - 36 * mm])
            hdr_tbl.setStyle(
                TableStyle([
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ])
            )
            story.append(hdr_tbl)
        except Exception:
            story.extend(title_block)
    else:
        story.extend(title_block)

    period_text = (
        f"{analytics.resolved_start_date} to {analytics.resolved_end_date}"
        if analytics.resolved_start_date and analytics.resolved_end_date
        else "All time"
    )
    filters_box = Table(
        [[
            _p(f"Reporting Period ({analytics.date_basis}): {period_text} ({resolved_tz})", subtitle_st),
        ], [
            _p("Applied Filters: " + " | ".join(analytics.applied_filters), subtitle_st),
        ]],
        colWidths=[usable_w],
    )
    filters_box.setStyle(
        TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ])
    )
    story.append(Spacer(1, 3 * mm))
    story.append(filters_box)

    if analytics.kpis.total_leads == 0:
        story.append(Spacer(1, 5 * mm))
        empty_box = Table(
            [[_p("No active leads match the selected filters for this reporting period.", subtitle_st)]],
            colWidths=[usable_w],
        )
        empty_box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEF2F2")), ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#FECACA")), ("PADDING", (0, 0), (-1, -1), 8)]))
        story.append(empty_box)

    k = analytics.kpis
    fin = analytics.financial_analytics

    # Section: Executive Summary
    if "executive_summary" in sections:
        story.append(_p("Executive Summary & Key Observations", sec_st))
        obs: List[str] = []
        if k.total_leads == 0:
            obs.append("No matching leads were recorded under the selected filters.")
        else:
            obs.append(
                f"Pipeline volume stands at {format_indian_number(k.total_leads)} distinct active lead(s) with "
                f"{format_indian_number(k.enrolled_leads)} enrolled ({_format_rate(k.enrolment_rate)} conversion rate)."
            )
            if analytics.source_analytics:
                top_src = analytics.source_analytics[0]
                obs.append(f"Primary lead source: {top_src.label} ({top_src.total_leads} leads, {top_src.enrolled_leads} enrolled).")
            if analytics.course_and_service_analytics.most_enquired_courses:
                top_crs = analytics.course_and_service_analytics.most_enquired_courses[0]
                obs.append(f"Top demanded course: {top_crs.label} ({top_crs.total_leads} inquiries, {_format_rate(top_crs.enrolment_rate)} enrolment rate).")
            obs.append(
                f"Follow-up posture: {k.overdue_follow_ups} overdue, {k.due_today_follow_ups} due today "
                f"(overlap: {k.due_today_overdue_overlap}), and {k.unscheduled_follow_ups} unscheduled."
            )
            if fin is not None:
                obs.append(
                    f"Recorded cumulative fees total {format_inr_pdf(fin.total_recorded_fees, has_rupee)} with "
                    f"{format_inr_pdf(fin.payments_received, has_rupee)} received ({_format_rate(fin.collection_rate)} collection rate) and "
                    f"{format_inr_pdf(fin.outstanding_payments, has_rupee)} outstanding across {fin.partially_paid_leads} partially paid lead(s)."
                )
        for line in obs:
            story.append(_p(f"• {line}", td_st))
            story.append(Spacer(1, 1.2 * mm))

    # Section: KPI Overview
    if "kpi_overview" in sections:
        story.append(_p("Overview KPI Snapshot", sec_st))
        kpi_cells = [
            ("Total Leads", format_indian_number(k.total_leads)),
            ("New Leads", format_indian_number(k.new_leads)),
            ("Interested", format_indian_number(k.interested_leads)),
            ("Prospects", format_indian_number(k.prospects_leads)),
            ("Enrolled Leads", format_indian_number(k.enrolled_leads)),
            ("Enrolment Rate", _format_rate(k.enrolment_rate)),
            ("Overdue Follow-ups", format_indian_number(k.overdue_follow_ups)),
            ("Follow-ups Due Today", format_indian_number(k.due_today_follow_ups)),
        ]
        row1 = [[_p(lbl, kpi_lbl_st), _p(val, kpi_val_st)] for lbl, val in kpi_cells[:4]]
        row2 = [[_p(lbl, kpi_lbl_st), _p(val, kpi_val_st)] for lbl, val in kpi_cells[4:]]
        kpi_tbl = Table([row1, row2], colWidths=[usable_w / 4] * 4)
        kpi_tbl.setStyle(
            TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#CBD5E1")),
                ("PADDING", (0, 0), (-1, -1), 6),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ])
        )
        story.append(kpi_tbl)

    # Section: Lead Growth Trend
    if "lead_growth" in sections:
        block = [
            _p(f"Lead Growth Trend ({analytics.growth_trend.granularity.capitalize()})", sec_st),
            _build_trend_drawing(analytics, font_reg),
            _p(analytics.growth_trend.enrolment_series_note, note_st),
        ]
        story.append(KeepTogether(block))

    # Section: Status Distribution
    if "status_distribution" in sections:
        status_rows: List[List[Any]] = [[_p("Status", th_st), _p("Leads", th_r_st), _p("% Share", th_r_st)]]
        for st in analytics.status_distribution:
            status_rows.append([_p(st.label, td_st), _p(format_indian_number(st.total_leads), td_r_st), _p(_format_rate(st.pct_of_leads), td_r_st)])
        st_tbl = _build_corporate_table(status_rows, [120, 75, 75], right_align_cols=(1, 2))
        pie_drawing = _build_status_pie_drawing(analytics.status_distribution, font_reg)
        pair_tbl = Table([[pie_drawing, st_tbl]], colWidths=[225, usable_w - 225])
        pair_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story.append(KeepTogether([_p("Lead Status Distribution (Current Snapshot)", sec_st), pair_tbl]))

    # Section: Lead Source Performance
    if "lead_source" in sections:
        src_items = analytics.source_analytics
        src_rows: List[List[Any]] = [[_p("Lead Source", th_st), _p("Leads", th_r_st), _p("Enrolled", th_r_st), _p("Conv. %", th_r_st), _p("Share %", th_r_st)]]
        for s in src_items:
            src_rows.append([
                _p(s.label, td_st),
                _p(format_indian_number(s.total_leads), td_r_st),
                _p(format_indian_number(s.enrolled_leads), td_r_st),
                _p(_format_rate(s.enrolment_rate), td_r_st),
                _p(_format_rate(s.pct_of_leads), td_r_st),
            ])
        cw = usable_w
        story.append(KeepTogether([
            _p("Lead Source Performance", sec_st),
            _build_horizontal_bar_drawing([(i.label, i.total_leads) for i in src_items], "#0A66FF", font_reg),
        ]))
        story.append(Spacer(1, 2 * mm))
        story.append(_build_corporate_table(src_rows, [cw * 0.44, cw * 0.14, cw * 0.14, cw * 0.14, cw * 0.14], right_align_cols=(1, 2, 3, 4)))

    # Section: Course & Service Performance
    if "course_service" in sections:
        cs = analytics.course_and_service_analytics
        story.append(_p("Course & Service Demand", sec_st))
        story.append(_p(cs.disclosure, note_st))
        story.append(Spacer(1, 1.5 * mm))
        cw = usable_w
        st_rows: List[List[Any]] = [[_p("Service Type", th_st), _p("Leads", th_r_st), _p("Enrolled", th_r_st), _p("Conv. %", th_r_st), _p("Share %", th_r_st)]]
        for row in cs.service_types:
            st_rows.append([_p(row.label, td_st), _p(row.total_leads, td_r_st), _p(row.enrolled_leads, td_r_st), _p(_format_rate(row.enrolment_rate), td_r_st), _p(_format_rate(row.pct_of_leads), td_r_st)])
        story.append(_build_corporate_table(st_rows, [cw * 0.44, cw * 0.14, cw * 0.14, cw * 0.14, cw * 0.14], right_align_cols=(1, 2, 3, 4)))
        if cs.most_enquired_courses:
            story.append(Spacer(1, 2.5 * mm))
            crs_rows: List[List[Any]] = [[_p("Course Name", th_st), _p("Inquiries", th_r_st), _p("Enrolled", th_r_st), _p("Conv. %", th_r_st)]]
            for c in cs.most_enquired_courses[:15]:
                crs_rows.append([_p(c.label, td_st), _p(c.total_leads, td_r_st), _p(c.enrolled_leads, td_r_st), _p(_format_rate(c.enrolment_rate), td_r_st)])
            story.append(_build_corporate_table(crs_rows, [cw * 0.55, cw * 0.15, cw * 0.15, cw * 0.15], right_align_cols=(1, 2, 3)))
        if cs.corporate_services:
            story.append(Spacer(1, 2.5 * mm))
            corp_rows: List[List[Any]] = [[_p("Corporate Service", th_st), _p("Leads", th_r_st), _p("Enrolled", th_r_st), _p("Conv. %", th_r_st)]]
            for cp in cs.corporate_services[:10]:
                corp_rows.append([_p(cp.label, td_st), _p(cp.total_leads, td_r_st), _p(cp.enrolled_leads, td_r_st), _p(_format_rate(cp.enrolment_rate), td_r_st)])
            story.append(_build_corporate_table(corp_rows, [cw * 0.55, cw * 0.15, cw * 0.15, cw * 0.15], right_align_cols=(1, 2, 3)))

    # Section: Follow-Up & Ageing Analysis
    if "follow_up" in sections:
        fu = analytics.follow_up_analytics
        cw = usable_w
        fu_rows: List[List[Any]] = [[_p("Mutually Exclusive Queue", th_st), _p("Leads", th_r_st), _p("% Share", th_r_st)]]
        for b in fu.mutually_exclusive_buckets:
            fu_rows.append([_p(b.label, td_st), _p(b.count, td_r_st), _p(_format_rate(b.pct_of_leads), td_r_st)])
        story.append(
            KeepTogether([
                _p("Follow-Up Analysis & Open Lead Ageing", sec_st),
                _build_corporate_table(fu_rows, [cw * 0.6, cw * 0.2, cw * 0.2], right_align_cols=(1, 2)),
                Spacer(1, 1.5 * mm),
                _p(f"Due Today total: {fu.due_today_count} (includes {fu.due_today_overdue_overlap} overdue earlier today) | Due Next 7 Days: {fu.due_next_7_days_count} | Upcoming: {fu.upcoming_count}", note_st),
            ])
        )
        story.append(Spacer(1, 2 * mm))
        story.append(
            KeepTogether([
                _build_horizontal_bar_drawing([(b.label, b.count) for b in analytics.lead_ageing.buckets], "#7C3AED", font_reg),
                _p(analytics.lead_ageing.note, note_st),
            ])
        )

    # Section: Financial Overview (Admin)
    if "financial_overview" in sections and fin is not None:
        story.append(_p("Financial Overview (Cumulative Balances)", sec_st))
        story.append(_p(fin.explanation, note_st))
        story.append(Spacer(1, 1.5 * mm))
        cw = usable_w
        fin_summary_rows = [
            [_p("Financial Metric", th_st), _p("Amount / Count", th_r_st)],
            [_p("Total Recorded Fees", td_st), _p(format_inr_pdf(fin.total_recorded_fees, has_rupee), td_r_st)],
            [_p("Total Payments Received", td_st), _p(format_inr_pdf(fin.payments_received, has_rupee), td_r_st)],
            [_p("Outstanding Payments", td_st), _p(format_inr_pdf(fin.outstanding_payments, has_rupee), td_r_st)],
            [_p("Collection Rate", td_st), _p(_format_rate(fin.collection_rate), td_r_st)],
            [_p("Fully Paid Leads", td_st), _p(format_indian_number(fin.fully_paid_leads), td_r_st)],
            [_p("Partially Paid Leads", td_st), _p(format_indian_number(fin.partially_paid_leads), td_r_st)],
            [_p("Payment Details Not Recorded", td_st), _p(format_indian_number(fin.unrecorded_payment_leads), td_r_st)],
        ]
        story.append(_build_corporate_table(fin_summary_rows, [cw * 0.65, cw * 0.35], right_align_cols=(1,)))

    # Section: Team Performance (Admin)
    if "team_performance" in sections and analytics.team_performance is not None:
        story.append(_p("Team Performance (Attributed by Current Lead Owner)", sec_st))
        cw = usable_w
        tm_rows: List[List[Any]] = [[
            _p("Member", th_st),
            _p("Owned", th_r_st),
            _p("New", th_r_st),
            _p("Enr.", th_r_st),
            _p("Conv.", th_r_st),
            _p("Ovd.", th_r_st),
            _p("Paid", th_r_st),
            _p("Outst.", th_r_st),
        ]]
        for tm in analytics.team_performance:
            tm_rows.append([
                _p(tm.name, td_st),
                _p(tm.total_owned_leads, td_r_st),
                _p(tm.new_leads, td_r_st),
                _p(tm.enrolled, td_r_st),
                _p(_format_rate(tm.enrolment_rate), td_r_st),
                _p(tm.overdue_follow_ups, td_r_st),
                _p(format_inr_pdf(tm.payments_received, has_rupee), td_r_st),
                _p(format_inr_pdf(tm.outstanding_payments, has_rupee), td_r_st),
            ])
        story.append(
            _build_corporate_table(
                tm_rows,
                [cw * 0.24, cw * 0.08, cw * 0.07, cw * 0.07, cw * 0.11, cw * 0.07, cw * 0.18, cw * 0.18],
                right_align_cols=(1, 2, 3, 4, 5, 6, 7),
            )
        )

    # Section: Geographical Analysis
    if "geographical" in sections:
        story.append(_p("Geographical Breakdown (Top Locations)", sec_st))
        cw = usable_w
        geo_rows: List[List[Any]] = [[_p("City", th_st), _p("Leads", th_r_st), _p("State / Region", th_st), _p("Leads", th_r_st)]]
        cities = analytics.geographical.top_cities[:8]
        states = analytics.geographical.top_states[:8]
        max_len = max(len(cities), len(states), 1)
        for idx in range(max_len):
            c_item = cities[idx] if idx < len(cities) else None
            s_item = states[idx] if idx < len(states) else None
            geo_rows.append([
                _p(c_item.label if c_item else "—", td_st),
                _p(c_item.total_leads if c_item else "—", td_r_st),
                _p(s_item.label if s_item else "—", td_st),
                _p(s_item.total_leads if s_item else "—", td_r_st),
            ])
        story.append(_build_corporate_table(geo_rows, [cw * 0.36, cw * 0.14, cw * 0.36, cw * 0.14], right_align_cols=(1, 3)))

    # Section: Data Quality & Activity
    if "data_quality" in sections:
        dq = analytics.data_quality
        story.append(_p("Data Quality & Activity Insights", sec_st))
        cw = usable_w
        dq_rows = [
            [_p("Hygiene / Activity Metric", th_st), _p("Count", th_r_st)],
            [_p("Leads Missing Recorded Source", td_st), _p(dq.missing_source_count, td_r_st)],
            [_p("Leads Without Scheduled Follow-Up", td_st), _p(dq.unscheduled_followup_count, td_r_st)],
            [_p("Leads Missing Course / Service Info", td_st), _p(dq.missing_service_or_course_count, td_r_st)],
            [_p("Open Leads Without Activity (>14 Days)", td_st), _p(dq.open_stale_14d_count if dq.open_stale_14d_count is not None else "Unavailable", td_r_st)],
            [_p("Comments Logged During Period", td_st), _p(dq.comments_count_in_period, td_r_st)],
            [_p("Workflow Status Changes During Period", td_st), _p(dq.status_changes_count_in_period, td_r_st)],
        ]
        story.append(_build_corporate_table(dq_rows, [cw * 0.75, cw * 0.25], right_align_cols=(1,)))
        story.append(Spacer(1, 1 * mm))
        story.append(_p(dq.activity_date_basis_note, note_st))

    # Optional Appendix: Detailed Filtered Leads
    if "detailed_leads" in sections and detailed_rows_data:
        story.append(_p(f"Appendix: Detailed Filtered Lead Listing ({len(detailed_rows_data)} leads)", sec_st))
        cw = usable_w
        det_rows: List[List[Any]] = [[
            _p("ID", th_st),
            _p("Lead Name", th_st),
            _p("Phone", th_st),
            _p("Status", th_st),
            _p("Owner", th_st),
            _p("Course / Service", th_st),
            _p("Payment", th_st),
            _p("Created", th_st),
        ]]
        for r in detailed_rows_data:
            det_rows.append([
                _p(r["lead_code"], td_st),
                _p(r["name"], td_st),
                _p(r["phone"], td_st),
                _p(r["status"], td_st),
                _p(r["owner"], td_st),
                _p(r["course"], td_st),
                _p(r["payment"], td_st),
                _p(r["created"], td_st),
            ])
        story.append(
            _build_corporate_table(
                det_rows,
                [cw * 0.08, cw * 0.145, cw * 0.13, cw * 0.105, cw * 0.115, cw * 0.16, cw * 0.15, cw * 0.115],
            )
        )

    doc.build(
        story,
        canvasmaker=lambda *a, **kw: _ManagementReportCanvas(
            *a,
            generated_label=generated_str,
            font_regular=font_reg,
            **kw,
        ),
    )
    pdf_bytes = buf.getvalue()
    filename = build_management_report_filename(analytics)

    logger.info(
        "AUDIT_EVENT management_report_pdf_generated actor_id=%s actor_email=%s report_type=%s matching_leads=%d filename=%s",
        actor.id,
        actor.email,
        request.report_type,
        analytics.kpis.total_leads,
        filename,
    )
    return pdf_bytes, filename, analytics
