"""add_lead_service_name

Revision ID: e6f7a8b9c0d1
Revises: d5e6f7a8b9c0
Create Date: 2026-12-23 15:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'e6f7a8b9c0d1'
down_revision: Union[str, None] = 'd5e6f7a8b9c0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'leads',
        sa.Column('service_name', sa.String(length=120), nullable=True),
    )
    op.create_index('ix_leads_service_name', 'leads', ['service_name'])


def downgrade() -> None:
    op.drop_index('ix_leads_service_name', table_name='leads')
    op.drop_column('leads', 'service_name')
