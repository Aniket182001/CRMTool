"""add_user_notifications

Revision ID: d5e6f7a8b9c0
Revises: c4d5e6f7a8b9
Create Date: 2026-12-23 14:35:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import app.models.crm


# revision identifiers, used by Alembic.
revision: str = 'd5e6f7a8b9c0'
down_revision: Union[str, None] = 'c4d5e6f7a8b9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column(
            'notification_sound_muted',
            sa.Boolean(),
            server_default=sa.false(),
            nullable=False,
        ),
    )

    op.create_table(
        'user_notifications',
        sa.Column('id', app.models.crm.GUID(), nullable=False),
        sa.Column('organization_id', app.models.crm.GUID(), nullable=False),
        sa.Column('user_id', app.models.crm.GUID(), nullable=False),
        sa.Column('actor_id', app.models.crm.GUID(), nullable=True),
        sa.Column('lead_id', app.models.crm.GUID(), nullable=True),
        sa.Column('event_type', sa.String(length=50), nullable=False),
        sa.Column('title', sa.String(length=180), nullable=False),
        sa.Column('message', sa.Text(), nullable=False),
        sa.Column('lead_code', sa.String(length=30), nullable=True),
        sa.Column('is_read', sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('dedupe_key', sa.String(length=255), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['actor_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['lead_id'], ['leads.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['organization_id'], ['organizations.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'dedupe_key', name='uq_user_notifications_user_dedupe'),
    )
    op.create_index('ix_user_notifications_organization_id', 'user_notifications', ['organization_id'])
    op.create_index('ix_user_notifications_user_id', 'user_notifications', ['user_id'])
    op.create_index('ix_user_notifications_actor_id', 'user_notifications', ['actor_id'])
    op.create_index('ix_user_notifications_lead_id', 'user_notifications', ['lead_id'])
    op.create_index(
        'ix_user_notifications_user_created',
        'user_notifications',
        ['user_id', 'created_at', 'id'],
    )
    op.create_index(
        'ix_user_notifications_user_unread',
        'user_notifications',
        ['user_id', 'is_read'],
    )


def downgrade() -> None:
    op.drop_index('ix_user_notifications_user_unread', table_name='user_notifications')
    op.drop_index('ix_user_notifications_user_created', table_name='user_notifications')
    op.drop_index('ix_user_notifications_lead_id', table_name='user_notifications')
    op.drop_index('ix_user_notifications_actor_id', table_name='user_notifications')
    op.drop_index('ix_user_notifications_user_id', table_name='user_notifications')
    op.drop_index('ix_user_notifications_organization_id', table_name='user_notifications')
    op.drop_table('user_notifications')
    op.drop_column('users', 'notification_sound_muted')
