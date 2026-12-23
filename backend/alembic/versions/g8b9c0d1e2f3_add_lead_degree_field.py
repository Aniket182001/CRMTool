"""add_lead_degree_field

Revision ID: g8b9c0d1e2f3
Revises: f7a8b9c0d1e2
Create Date: 2026-12-23 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'g8b9c0d1e2f3'
down_revision: Union[str, None] = 'f7a8b9c0d1e2'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'leads',
        sa.Column('degree_field', sa.String(length=200), nullable=True),
    )

    bind = op.get_bind()
    rows = bind.execute(
        sa.text(
            "SELECT id, service_type, course, specialization FROM leads "
            "WHERE degree_field IS NULL AND (course IS NOT NULL OR specialization IS NOT NULL)"
        )
    ).fetchall()
    for lead_id, service_type, course, specialization in rows:
        clean_course = course.strip() if course else ""
        clean_spec = specialization.strip() if specialization else ""
        if service_type == "Training":
            combined = clean_spec
        else:
            parts = [p for p in (clean_course, clean_spec) if p]
            combined = " - ".join(parts)
        if combined:
            bind.execute(
                sa.text("UPDATE leads SET degree_field = :val WHERE id = :id"),
                {"val": combined[:200], "id": lead_id},
            )


def downgrade() -> None:
    op.drop_column('leads', 'degree_field')
