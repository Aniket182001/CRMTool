"""enforce_single_system_installation

Revision ID: c4d5e6f7a8b9
Revises: b2c3d4e5f6a8
Create Date: 2026-12-22 22:15:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'c4d5e6f7a8b9'
down_revision: Union[str, None] = 'b2c3d4e5f6a8'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    orgs = conn.execute(
        sa.text('SELECT id, name, slug FROM organizations ORDER BY created_at ASC, id ASC')
    ).fetchall()

    if len(orgs) > 1:
        org_summary = '; '.join(
            f"{name} (slug={slug}, id={org_id})" for org_id, name, slug in orgs
        )
        raise RuntimeError(
            "Single-system migration aborted safely: detected "
            f"{len(orgs)} organizations in this database ({org_summary}). "
            "TrackEdge CRM enforces one system per installation and will not silently "
            "merge or discard multi-organization data. Resolve before re-running migration: "
            "(1) Create one separate database/installation per organization from backup and "
            "remove the extra organizations in each copy; or "
            "(2) Explicitly consolidate or export/remove extra organizations into the single "
            "target record before running 'alembic upgrade head'."
        )

    op.add_column(
        'organizations',
        sa.Column('singleton_key', sa.Integer(), server_default='1', nullable=False),
    )
    with op.batch_alter_table('organizations') as batch_op:
        batch_op.create_unique_constraint('uq_organizations_singleton_key', ['singleton_key'])
        batch_op.create_check_constraint('ck_organizations_singleton_key', 'singleton_key = 1')


def downgrade() -> None:
    with op.batch_alter_table('organizations') as batch_op:
        batch_op.drop_constraint('ck_organizations_singleton_key', type_='check')
        batch_op.drop_constraint('uq_organizations_singleton_key', type_='unique')
        batch_op.drop_column('singleton_key')
