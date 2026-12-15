"""upgrade_lead_code_to_secure_format

Revision ID: b2c3d4e5f6a7
Revises: a1f2e3d4c5b6
Create Date: 2026-12-13 14:00:00.000000

"""
from collections import defaultdict
from datetime import datetime, timezone
import secrets
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b2c3d4e5f6a7'
down_revision: Union[str, None] = 'a1f2e3d4c5b6'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

SAFE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def _parse_yymm(created_at_val: object) -> str:
    if isinstance(created_at_val, datetime):
        dt = created_at_val if created_at_val.tzinfo else created_at_val.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).strftime("%y%m")
    if isinstance(created_at_val, str) and created_at_val.strip():
        try:
            dt = datetime.fromisoformat(created_at_val.replace("Z", "+00:00"))
            return dt.strftime("%y%m")
        except ValueError:
            pass
    return datetime.now(timezone.utc).strftime("%y%m")


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(
        sa.text('SELECT id, organization_id, created_at FROM leads ORDER BY created_at ASC, id ASC')
    ).fetchall()
    used_per_org: dict[str, set[str]] = defaultdict(set)
    for lead_id, org_id, created_at in rows:
        org_key = str(org_id)
        yymm = _parse_yymm(created_at)
        while True:
            token = "".join(secrets.choice(SAFE_ALPHABET) for _ in range(6))
            code = f"LD-{yymm}-{token}"
            if code not in used_per_org[org_key]:
                used_per_org[org_key].add(code)
                break
        conn.execute(
            sa.text('UPDATE leads SET lead_code = :code WHERE id = :lead_id'),
            {'code': code, 'lead_id': lead_id},
        )


def downgrade() -> None:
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
