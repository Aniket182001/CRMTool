"""Tests for the idempotent production admin bootstrap CLI."""
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.database import Base
from app.core.security import verify_password
from app.models.crm import MembershipStatus, OrgRole, Organization, OrganizationMembership, User
from scripts import bootstrap_admin as bootstrap_mod


@pytest.mark.asyncio
async def test_bootstrap_admin_is_idempotent_and_resets_password(tmp_path, monkeypatch):
    db_path = tmp_path / "bootstrap_test.db"
    test_engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", future=True)
    test_session_factory = async_sessionmaker(
        bind=test_engine, class_=AsyncSession, autocommit=False, autoflush=False, expire_on_commit=False
    )

    async with test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    monkeypatch.setattr(bootstrap_mod, "AsyncSessionLocal", test_session_factory)

    try:
        # 1. First run creates single system record, user, and ADMIN membership
        first = await bootstrap_mod.bootstrap_admin(
            system_name="OpexAI Academy",
            system_slug="opexai-academy",
            admin_name="Ops Admin",
            admin_email="Admin@OpexAIgen.com",
            password="InitialStrongPassword!1",
        )
        assert first == {
            "system": "opexai-academy (created)",
            "user": "admin@opexaigen.com (created)",
            "role": "created",
        }

        # 2. Second run reuses single system record without duplicating records
        second = await bootstrap_mod.bootstrap_admin(
            system_name="OpexAI Academy",
            system_slug="opexai-academy",
            admin_name="Ops Admin",
            admin_email="admin@opexaigen.com",
            password=None,
        )
        assert second == {
            "system": "opexai-academy (existing)",
            "user": "admin@opexaigen.com (existing)",
            "role": "existing",
        }

        # 3. Password reset rotates password hash and increments token_version
        third = await bootstrap_mod.bootstrap_admin(
            system_name="OpexAI Academy",
            system_slug="opexai-academy",
            admin_name="Ops Admin",
            admin_email="admin@opexaigen.com",
            password="RotatedStrongPassword!2",
            reset_password=True,
        )
        assert third["user"] == "admin@opexaigen.com (password_reset)"

        # 4. Bootstrapping a second admin reuses the existing single system record even with default slug
        fourth = await bootstrap_mod.bootstrap_admin(
            admin_name="Second Admin",
            admin_email="second-admin@opexaigen.com",
            password="SecondStrongPassword!3",
        )
        assert fourth == {
            "system": "opexai-academy (existing)",
            "user": "second-admin@opexaigen.com (created)",
            "role": "created",
        }

        async with test_session_factory() as verify_session:
            orgs = (await verify_session.scalars(select(Organization))).all()
            users = (await verify_session.scalars(select(User))).all()
            memberships = (await verify_session.scalars(select(OrganizationMembership))).all()

            assert len(orgs) == 1
            assert orgs[0].singleton_key == 1
            assert len(users) == 2
            assert len(memberships) == 2
            assert all(m.role == OrgRole.ADMIN.value for m in memberships)
            assert all(m.status == MembershipStatus.ACTIVE.value for m in memberships)
            assert users[0].token_version == 2
            assert verify_password("RotatedStrongPassword!2", users[0].password_hash)
    finally:
        await test_engine.dispose()
