"""add_lead_payment_tracking

Revision ID: a1b2c3d4e5f7
Revises: f6a7b8c9d0e1
Create Date: 2026-12-22 20:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a1b2c3d4e5f7'
down_revision: Union[str, None] = 'f6a7b8c9d0e1'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('leads', sa.Column('payment_status', sa.String(length=20), nullable=True))
    op.add_column(
        'leads',
        sa.Column('payment_paid_amount', sa.Numeric(precision=12, scale=2, asdecimal=False), nullable=True),
    )
    op.add_column(
        'leads',
        sa.Column('payment_remaining_amount', sa.Numeric(precision=12, scale=2, asdecimal=False), nullable=True),
    )
    op.add_column('leads', sa.Column('payment_updated_at', sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table('leads') as batch_op:
        batch_op.drop_column('payment_updated_at')
        batch_op.drop_column('payment_remaining_amount')
        batch_op.drop_column('payment_paid_amount')
        batch_op.drop_column('payment_status')
