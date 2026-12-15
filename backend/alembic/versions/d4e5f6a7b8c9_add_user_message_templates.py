"""add_user_message_templates

Revision ID: d4e5f6a7b8c9
Revises: c3d4e5f6a7b8
Create Date: 2026-12-13 17:30:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import app.models.crm


# revision identifiers, used by Alembic.
revision: str = 'd4e5f6a7b8c9'
down_revision: Union[str, None] = 'c3d4e5f6a7b8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'user_message_templates',
        sa.Column('id', app.models.crm.GUID(), nullable=False),
        sa.Column('user_id', app.models.crm.GUID(), nullable=False),
        sa.Column('channel', sa.String(length=20), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('subject', sa.String(length=255), nullable=True),
        sa.Column('body', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "channel IN ('whatsapp', 'email')",
            name='ck_user_message_templates_channel',
        ),
        sa.CheckConstraint(
            'length(trim(name)) > 0',
            name='ck_user_message_templates_name_nonempty',
        ),
        sa.CheckConstraint(
            'length(trim(body)) > 0',
            name='ck_user_message_templates_body_nonempty',
        ),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_user_message_templates_user_id',
        'user_message_templates',
        ['user_id'],
        unique=False,
    )
    op.create_index(
        'ix_user_templates_user_channel_updated',
        'user_message_templates',
        ['user_id', 'channel', 'updated_at'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        'ix_user_templates_user_channel_updated',
        table_name='user_message_templates',
    )
    op.drop_index(
        'ix_user_message_templates_user_id',
        table_name='user_message_templates',
    )
    op.drop_table('user_message_templates')
