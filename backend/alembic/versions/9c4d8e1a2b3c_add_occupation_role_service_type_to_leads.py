"""add_occupation_role_service_type_to_leads

Revision ID: 9c4d8e1a2b3c
Revises: 7b2e9c4a1d5f
Create Date: 2026-12-13 13:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '9c4d8e1a2b3c'
down_revision: Union[str, None] = '7b2e9c4a1d5f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('leads', sa.Column('occupation', sa.String(length=50), nullable=True))
    op.add_column('leads', sa.Column('role', sa.String(length=120), nullable=True))
    op.add_column('leads', sa.Column('service_type', sa.String(length=120), nullable=True))
    op.create_index(op.f('ix_leads_occupation'), 'leads', ['occupation'], unique=False)
    op.create_index(op.f('ix_leads_service_type'), 'leads', ['service_type'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_leads_service_type'), table_name='leads')
    op.drop_index(op.f('ix_leads_occupation'), table_name='leads')
    op.drop_column('leads', 'service_type')
    op.drop_column('leads', 'role')
    op.drop_column('leads', 'occupation')
