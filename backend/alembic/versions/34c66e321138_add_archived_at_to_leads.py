"""add_archived_at_to_leads

Revision ID: 34c66e321138
Revises: 51ddb4d46cef
Create Date: 2026-10-25 15:29:01.244655

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '34c66e321138'
down_revision: Union[str, None] = '51ddb4d46cef'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('leads', sa.Column('archived_at', sa.DateTime(timezone=True), nullable=True))
    op.create_index(op.f('ix_leads_archived_at'), 'leads', ['archived_at'], unique=False)
    op.create_index('ix_leads_org_archived', 'leads', ['organization_id', 'archived_at'], unique=False)


def downgrade() -> None:
    op.drop_index('ix_leads_org_archived', table_name='leads')
    op.drop_index(op.f('ix_leads_archived_at'), table_name='leads')
    op.drop_column('leads', 'archived_at')
