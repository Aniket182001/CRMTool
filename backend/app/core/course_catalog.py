"""Shared course catalogue seeded from the AIQM India programme directory."""
import uuid
from datetime import datetime, timezone
from typing import Tuple

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

# Extracted from https://aiqmindia.com/programs/ (87 distinct programmes).
AIQM_PROGRAMME_CATALOG: Tuple[str, ...] = (
    "Lean Six Sigma White Belt",
    "AI-Integrated Lean Six Sigma Yellow Belt",
    "Lean Six Sigma Yellow Belt in Supply Chain",
    "Lean Six Sigma Yellow Belt - Facilities Management",
    "Lean Six Sigma Yellow Belt - Healthcare",
    "AI-Integrated Lean Six Sigma Green Belt",
    "Design for Six Sigma (DFSS Green Belt)",
    "Lean Six Sigma Green Belt in Supply Chain",
    "Lean Six Sigma Green Belt - Facilities Management",
    "Lean Six Sigma Green Belt - Healthcare",
    "Lean Six Sigma Black Belt",
    "Lean Six Sigma Master Black Belt",
    "Chief AI Lean Six Sigma Champion for Senior Management",
    "DMAIC Practitioner for IT Processes",
    "Lean Six Sigma Champion for Senior Management",
    "Online Lean Six Sigma Yellow Belt Certification Course",
    "Online Lean Six Sigma Green Belt Certification Course",
    "Online Lean Six Sigma Black Belt Certification Course",
    "Certification in Total Quality Management",
    "PGD in Total Quality Management",
    "Behavior-Based Quality Management",
    "AI-Integrated Certification in Total Quality Management",
    "Certified TQM Manager",
    "Diploma in Total Quality Management",
    "Root Cause Analysis & Mistake Proofing",
    "Value Stream Mapping (VSM)",
    "3P Methodology - Production Preparation Process",
    "Driving Continuous Improvement through Kaizen & Lean Management",
    "Certified Lean Practitioner",
    "Certified Kaizen Lean Manager",
    "Manufacturing Excellence through Lean, TQM & TPM",
    "Online Certified Lean Practitioner Course",
    "Online Certified TQM Manager Course",
    "Online Certified Kaizen Lean Manager Course",
    "Online Post Graduate Program in TQM Manager (PGP)",
    "AI Driven Project Management Certified Professional",
    "Training on AI-Powered Quality Control for Inspection of Solar Panels",
    "Leveraging AI for Operational / Manufacturing Excellence",
    "Behavior-Based Risk Management",
    "Diploma in Risk Management",
    "Certified APQP Practitioner",
    "Seven QC Tools & 8D Problem-Solving Professional",
    "8D Problem-Solving with Data Analysis & Poka Yoke",
    "7 New QC Tools",
    "Certified SPC Professional",
    "Certified FMEA Professional",
    "AIAG & VDA DFMEA & PFMEA Ver. 1.0",
    "Certified PPAP Practitioner",
    "5S Housekeeping Professional",
    "Certified TPM Professional",
    "Certified Professional in Sustainable Waste Management",
    "Supplier Quality Professional",
    "Global Supply Chain Manager Certification Course",
    "Measurement System Analysis (MSA) Training Program",
    "Certified KPI Professional",
    "Certified Performance Manager",
    "Business Analytics Professional",
    "Awareness Course for ISO 9001",
    "Awareness Course for ISO 14001",
    "Awareness Course for ISO 27001",
    "Awareness Course for ISO 42001",
    "Awareness Course for ISO 45001",
    "Awareness Course for ISO 50001",
    "Awareness Course for AS9100D",
    "Awareness Course for IATF 16949:2016",
    "CE Marking Awareness Course",
    "Internal Auditor for ISO 9001",
    "Internal Auditor for ISO 14001",
    "Internal Auditor for ISO 27001",
    "Internal Auditor for ISO 42001",
    "Internal Auditor for ISO 45001",
    "Internal Auditor for ISO 50001",
    "Internal Auditor for ISO 13485",
    "Internal Auditor for IATF 16949:2016",
    "Internal Auditor for GMP Standard",
    "Lead Implementer for ISO 9001",
    "Lead Implementer for ISO 14001",
    "Lead Implementer for ISO 27001",
    "Lead Implementer for ISO 42001",
    "ISO 42001:2023 AI Management System Implementer & Internal Auditor",
    "Lead Implementer for ISO 45001",
    "Lead Implementer for ISO 50001",
    "Internal Auditor for ISO 17025",
    "AS9100:2016 Revision-D (QMS) Internal Auditor",
    "ISO 45001:2018 OHSMS Lead Auditor",
    "Online ISO 9001 : 2015 QMS Implementer",
    "Online Diploma in ISO 9001 : 2015 Quality Management System",
)


def normalize_course_name(raw_name: str) -> Tuple[str, str]:
    """Collapse inner whitespace for display and return (display_name, lowercase_key)."""
    display_name = " ".join(raw_name.split())
    return display_name, display_name.lower()


async def ensure_system_courses_seeded(
    db: AsyncSession,
    *,
    system_id: uuid.UUID,
) -> bool:
    """Seed the system course catalogue once when a system has no courses yet."""
    from app.models.crm import Course

    has_any = await db.scalar(
        select(Course.id).where(Course.organization_id == system_id).limit(1)
    )
    if has_any is not None:
        return False

    now = datetime.now(timezone.utc)
    seen_keys = set()
    rows = []
    for raw_title in AIQM_PROGRAMME_CATALOG:
        display_name, norm_key = normalize_course_name(raw_title)
        if not display_name or norm_key in seen_keys:
            continue
        seen_keys.add(norm_key)
        rows.append(
            {
                "id": uuid.uuid4(),
                "organization_id": system_id,
                "name": display_name,
                "normalized_name": norm_key,
                "created_by_id": None,
                "created_at": now,
            }
        )

    if not rows:
        return False

    dialect_name = db.bind.dialect.name if db.bind is not None else ""
    if dialect_name == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as pg_insert

        stmt = pg_insert(Course).values(rows).on_conflict_do_nothing(
            constraint="uq_courses_org_normalized_name"
        )
        await db.execute(stmt)
    elif dialect_name == "sqlite":
        stmt = sqlite_insert(Course).values(rows).on_conflict_do_nothing(
            index_elements=["organization_id", "normalized_name"]
        )
        await db.execute(stmt)
    else:
        for row in rows:
            db.add(Course(**row))
    await db.flush()
    return True
