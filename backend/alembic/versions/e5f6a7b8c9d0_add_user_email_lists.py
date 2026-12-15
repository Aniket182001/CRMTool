"""add_user_email_lists

Revision ID: e5f6a7b8c9d0
Revises: d4e5f6a7b8c9
Create Date: 2026-12-13 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import app.models.crm


# revision identifiers, used by Alembic.
revision: str = 'e5f6a7b8c9d0'
down_revision: Union[str, None] = 'd4e5f6a7b8c9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'user_email_lists',
        sa.Column('id', app.models.crm.GUID(), nullable=False),
        sa.Column('user_id', app.models.crm.GUID(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('emails', app.models.crm.CompatibleJSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            'length(trim(name)) > 0',
            name='ck_user_email_lists_name_nonempty',
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_user_email_lists_user_id',
        'user_email_lists',
        ['user_id'],
        unique=False,
    )
    op.create_index(
        'ix_user_email_lists_user_updated',
        'user_email_lists',
        ['user_id', 'updated_at'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        'ix_user_email_lists_user_updated',
        table_name='user_email_lists',
    )
    op.drop_index(
        'ix_user_email_lists_user_id',
        table_name='user_email_lists',
    )
    op.drop_table('user_email_lists')
