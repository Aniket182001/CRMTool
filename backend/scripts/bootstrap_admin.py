"""Idempotent CLI to bootstrap the single TrackEdge ERP installation and initial system admin.

Usage (from backend/ directory with .env loaded):
    python scripts/bootstrap_admin.py \
        --name "System Admin" \
        --email "admin@company.com"

Reads the admin password from TRACKEDGE_ADMIN_PASSWORD (or prompts interactively
via getpass when the env var is unset) so plaintext secrets never appear in shell
history or source control.
"""
from __future__ import annotations

import argparse
import asyncio
import getpass
import os
import re
import sys
from pathlib import Path

from sqlalchemy import select

# Ensure backend root is importable when invoked as `python scripts/bootstrap_admin.py`
_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.core.database import AsyncSessionLocal, engine  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models.crm import (  # noqa: E402
    MembershipStatus,
    OrgRole,
    Organization,
    OrganizationMembership,
    User,
)

_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


def _resolve_password(password_env: str, required: bool) -> str | None:
    """Read password from env var or secure interactive prompt."""
    env_val = os.environ.get(password_env)
    if env_val:
        return env_val
    if not required:
        return None
    if not sys.stdin.isatty():
        raise RuntimeError(
            f"Password is required when creating a user in non-interactive mode. "
            f"Set {password_env} environment variable."
        )
    first = getpass.getpass("Enter initial system admin password (min 8 chars): ")
    confirm = getpass.getpass("Confirm system admin password: ")
    if first != confirm:
        raise ValueError("Passwords do not match.")
    return first


async def bootstrap_admin(
    admin_name: str,
    admin_email: str,
    password: str | None,
    system_name: str = "TrackEdge ERP",
    system_slug: str = "default",
    reset_password: bool = False,
) -> dict[str, str]:
    """Initialize the single system record (if missing) and create/promote a system admin."""
    normalized_slug = system_slug.strip().lower()
    if not _SLUG_RE.match(normalized_slug):
        raise ValueError(
            f"Invalid system slug '{system_slug}'. Use lowercase letters, digits, and hyphens."
        )

    normalized_email = admin_email.strip().lower()
    if "@" not in normalized_email or len(normalized_email) < 5:
        raise ValueError(f"Invalid email address: '{admin_email}'.")

    async with AsyncSessionLocal() as session:
        orgs = (
            await session.execute(
                select(Organization).order_by(Organization.created_at.asc(), Organization.id.asc()).limit(2)
            )
        ).scalars().all()
        if len(orgs) > 1:
            raise RuntimeError(
                f"Detected {len(orgs)} organization records; resolve multi-org state before bootstrapping."
            )

        if len(orgs) == 1:
            system = orgs[0]
            system_action = "existing"
        else:
            system = Organization(
                name=system_name.strip() or "TrackEdge ERP",
                slug=normalized_slug,
                singleton_key=1,
            )
            session.add(system)
            await session.flush()
            system_action = "created"

        user = await session.scalar(select(User).where(User.email == normalized_email))
        user_action = "existing"
        if user is None:
            if not password:
                raise ValueError("A password (min 8 chars) is required to create a new admin user.")
            user = User(
                name=admin_name.strip(),
                email=normalized_email,
                password_hash=hash_password(password),
                is_active=True,
            )
            session.add(user)
            await session.flush()
            user_action = "created"
        else:
            if not user.is_active:
                user.is_active = True
                user_action = "reactivated"
            if reset_password:
                if not password:
                    raise ValueError("--reset-password requires a password.")
                user.password_hash = hash_password(password)
                user.token_version += 1
                user_action = "password_reset"

        membership = await session.scalar(
            select(OrganizationMembership).where(
                OrganizationMembership.organization_id == system.id,
                OrganizationMembership.user_id == user.id,
            )
        )
        membership_action = "existing"
        if membership is None:
            membership = OrganizationMembership(
                organization_id=system.id,
                user_id=user.id,
                role=OrgRole.ADMIN.value,
                status=MembershipStatus.ACTIVE.value,
            )
            session.add(membership)
            membership_action = "created"
        elif (
            membership.role != OrgRole.ADMIN.value
            or membership.status != MembershipStatus.ACTIVE.value
        ):
            membership.role = OrgRole.ADMIN.value
            membership.status = MembershipStatus.ACTIVE.value
            membership_action = "promoted_to_admin"

        await session.commit()

    return {
        "system": f"{system.slug} ({system_action})",
        "user": f"{normalized_email} ({user_action})",
        "role": membership_action,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Bootstrap the single TrackEdge ERP installation and initial system admin."
    )
    parser.add_argument(
        "--system-name",
        "--org-name",
        dest="system_name",
        default="TrackEdge ERP",
        help="Internal installation display name (default: TrackEdge ERP)",
    )
    parser.add_argument(
        "--system-slug",
        "--org-slug",
        dest="system_slug",
        default="default",
        help="Internal installation slug (default: default)",
    )
    parser.add_argument("--name", required=True, help="System admin full name")
    parser.add_argument("--email", required=True, help="System admin login email")
    parser.add_argument(
        "--password-env",
        default="TRACKEDGE_ADMIN_PASSWORD",
        help="Environment variable containing the admin password (default: TRACKEDGE_ADMIN_PASSWORD)",
    )
    parser.add_argument(
        "--reset-password",
        action="store_true",
        help="Update the user's password if the user already exists",
    )
    args = parser.parse_args()

    async def _run() -> dict[str, str]:
        try:
            async with AsyncSessionLocal() as probe_session:
                existing = await probe_session.scalar(
                    select(User).where(User.email == args.email.strip().lower())
                )
            needs_password = existing is None or args.reset_password
            password = _resolve_password(args.password_env, required=needs_password)
            return await bootstrap_admin(
                admin_name=args.name,
                admin_email=args.email,
                password=password,
                system_name=args.system_name,
                system_slug=args.system_slug,
                reset_password=args.reset_password,
            )
        finally:
            await engine.dispose()

    summary = asyncio.run(_run())
    print(
        f"Bootstrap complete: system={summary['system']}, "
        f"user={summary['user']}, role={summary['role']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
