"""add_lead_services_table

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-13 17:10:00.000000

"""
from datetime import datetime, timezone
from typing import Sequence, Union
import uuid

from alembic import op
import sqlalchemy as sa
import app.models.crm


# revision identifiers, used by Alembic.
revision: str = 'c3d4e5f6a7b8'
down_revision: Union[str, None] = 'b2c3d4e5f6a7'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'lead_services',
        sa.Column('id', app.models.crm.GUID(), nullable=False),
        sa.Column('organization_id', app.models.crm.GUID(), nullable=False),
        sa.Column('lead_id', app.models.crm.GUID(), nullable=False),
        sa.Column('service_name', sa.String(length=120), nullable=False),
        sa.Column('added_by_id', app.models.crm.GUID(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            'length(trim(service_name)) > 0',
            name='ck_lead_services_name_nonempty',
        ),
        sa.ForeignKeyConstraint(['added_by_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['lead_id'], ['leads.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_lead_services_added_by_id', 'lead_services', ['added_by_id'], unique=False)
    op.create_index('ix_lead_services_lead_created', 'lead_services', ['lead_id', 'created_at', 'id'], unique=False)
    op.create_index('ix_lead_services_org_name', 'lead_services', ['organization_id', 'service_name'], unique=False)
    op.create_index('ix_lead_services_organization_id', 'lead_services', ['organization_id'], unique=False)

    # Backfill initial service_type from leads into lead_services
    conn = op.get_bind()
    rows = conn.execute(
        sa.text(
            "SELECT id, organization_id, service_type, created_by_id, created_at "
            "FROM leads WHERE service_type IS NOT NULL AND length(trim(service_type)) > 0"
        )
    ).fetchall()
    is_pg = conn.dialect.name == 'postgresql'
    now = datetime.now(timezone.utc)
    for lead_id, org_id, service_type, created_by_id, created_at in rows:
        new_id = uuid.uuid4()
        conn.execute(
            sa.text(
                "INSERT INTO lead_services (id, organization_id, lead_id, service_name, added_by_id, created_at) "
                "VALUES (:id, :org_id, :lead_id, :service_name, :added_by_id, :created_at)"
            ),
            {
                'id': new_id if is_pg else str(new_id),
                'org_id': org_id,
                'lead_id': lead_id,
                'service_name': service_type.strip(),
                'added_by_id': created_by_id,
                'created_at': created_at or now,
            },
        )


def downgrade() -> None:
    op.drop_index('ix_lead_services_organization_id', table_name='lead_services')
    op.drop_index('ix_lead_services_org_name', table_name='lead_services')
    op.drop_index('ix_lead_services_lead_created', table_name='lead_services')
    op.drop_index('ix_lead_services_added_by_id', table_name='lead_services')
    op.drop_table('lead_services')
