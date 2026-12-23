"""add_shared_courses_catalog

Revision ID: f7a8b9c0d1e2
Revises: e6f7a8b9c0d1
Create Date: 2026-12-23 15:30:00.000000

"""
from datetime import datetime, timezone
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa
import app.models.crm

from app.core.course_catalog import AIQM_PROGRAMME_CATALOG, normalize_course_name


# revision identifiers, used by Alembic.
revision: str = 'f7a8b9c0d1e2'
down_revision: Union[str, None] = 'e6f7a8b9c0d1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'courses',
        sa.Column('id', app.models.crm.GUID(), nullable=False),
        sa.Column('organization_id', app.models.crm.GUID(), nullable=False),
        sa.Column('name', sa.String(length=100), nullable=False),
        sa.Column('normalized_name', sa.String(length=100), nullable=False),
        sa.Column('created_by_id', app.models.crm.GUID(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint('length(trim(name)) > 0', name='ck_courses_name_nonempty'),
        sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('organization_id', 'normalized_name', name='uq_courses_org_normalized_name'),
    )
    op.create_index('ix_courses_organization_id', 'courses', ['organization_id'])
    op.create_index('ix_courses_created_by_id', 'courses', ['created_by_id'])
    op.create_index('ix_courses_org_name', 'courses', ['organization_id', 'name'])

    bind = op.get_bind()
    org_ids = [row[0] for row in bind.execute(sa.text("SELECT id FROM organizations")).fetchall()]
    if org_ids:
        now = datetime.now(timezone.utc)
        courses_table = sa.table(
            'courses',
            sa.column('id', app.models.crm.GUID()),
            sa.column('organization_id', app.models.crm.GUID()),
            sa.column('name', sa.String),
            sa.column('normalized_name', sa.String),
            sa.column('created_by_id', app.models.crm.GUID()),
            sa.column('created_at', sa.DateTime(timezone=True)),
        )
        rows = []
        for org_id in org_ids:
            seen = set()
            for raw_title in AIQM_PROGRAMME_CATALOG:
                display_name, norm_key = normalize_course_name(raw_title)
                if not display_name or norm_key in seen:
                    continue
                seen.add(norm_key)
                rows.append(
                    {
                        'id': str(uuid.uuid4()),
                        'organization_id': str(org_id),
                        'name': display_name,
                        'normalized_name': norm_key,
                        'created_by_id': None,
                        'created_at': now,
                    }
                )
        if rows:
            op.bulk_insert(courses_table, rows)


def downgrade() -> None:
    op.drop_index('ix_courses_org_name', table_name='courses')
    op.drop_index('ix_courses_created_by_id', table_name='courses')
    op.drop_index('ix_courses_organization_id', table_name='courses')
    op.drop_table('courses')
