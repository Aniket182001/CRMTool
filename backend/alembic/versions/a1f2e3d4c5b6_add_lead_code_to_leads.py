"""add_lead_code_to_leads

Revision ID: a1f2e3d4c5b6
Revises: 9c4d8e1a2b3c
Create Date: 2026-12-13 13:45:00.000000

"""
from collections import defaultdict
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1f2e3d4c5b6'
down_revision: Union[str, None] = '9c4d8e1a2b3c'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('leads', sa.Column('lead_code', sa.String(length=30), nullable=True))

    conn = op.get_bind()
    rows = conn.execute(
        sa.text('SELECT id, organization_id FROM leads ORDER BY created_at ASC, id ASC')
    ).fetchall()
    counters: dict[str, int] = defaultdict(int)
    for lead_id, org_id in rows:
        org_key = str(org_id)
        counters[org_key] += 1
        code = f"LD-{counters[org_key]:04d}"
        conn.execute(
            sa.text('UPDATE leads SET lead_code = :code WHERE id = :lead_id'),
            {'code': code, 'lead_id': lead_id},
        )

    op.create_index(op.f('ix_leads_lead_code'), 'leads', ['lead_code'], unique=False)
    with op.batch_alter_table('leads') as batch_op:
        batch_op.create_unique_constraint('uq_leads_org_lead_code', ['organization_id', 'lead_code'])


def downgrade() -> None:
    with op.batch_alter_table('leads') as batch_op:
        batch_op.drop_constraint('uq_leads_org_lead_code', type_='unique')
    op.drop_index(op.f('ix_leads_lead_code'), table_name='leads')
    op.drop_column('leads', 'lead_code')
