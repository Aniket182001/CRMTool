"""add_lead_comments_and_token_version

Revision ID: 7b2e9c4a1d5f
Revises: 34c66e321138
Create Date: 2026-12-04 23:45:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
import app.models.crm


# revision identifiers, used by Alembic.
revision: str = '7b2e9c4a1d5f'
down_revision: Union[str, None] = '34c66e321138'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'users',
        sa.Column('token_version', sa.Integer(), server_default='1', nullable=False),
    )
    op.create_table(
        'lead_comments',
        sa.Column('id', app.models.crm.GUID(), nullable=False),
        sa.Column('lead_id', app.models.crm.GUID(), nullable=False),
        sa.Column('author_id', app.models.crm.GUID(), nullable=True),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            'length(trim(content)) > 0',
            name='ck_lead_comments_content_nonempty',
        ),
        sa.ForeignKeyConstraint(['author_id'], ['users.id'], ondelete='SET NULL'),
        sa.ForeignKeyConstraint(['lead_id'], ['leads.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_lead_comments_author_id',
        'lead_comments',
        ['author_id'],
        unique=False,
    )
    op.create_index(
        'ix_lead_comments_lead_created_id',
        'lead_comments',
        ['lead_id', 'created_at', 'id'],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index('ix_lead_comments_lead_created_id', table_name='lead_comments')
    op.drop_index('ix_lead_comments_author_id', table_name='lead_comments')
    op.drop_table('lead_comments')
    op.drop_column('users', 'token_version')
