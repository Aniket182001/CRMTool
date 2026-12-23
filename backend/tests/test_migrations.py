"""Tests for reversible Alembic migrations against a disposable SQLite database."""
import os
import pathlib
import subprocess
import sys

from sqlalchemy import create_engine, inspect


BACKEND_DIR = pathlib.Path(__file__).resolve().parents[1]


def _run_alembic(sqlite_url: str, *args: str) -> None:
    env = os.environ.copy()
    env["DATABASE_URL"] = sqlite_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, (
        f"alembic {' '.join(args)} failed (code={result.returncode}):\n"
        f"STDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )


def test_alembic_upgrade_downgrade_reupgrade_cycle(tmp_path: pathlib.Path):
    """Verify full upgrade -> downgrade -> re-upgrade cycle for Phase 8.2 revision."""
    db_file = tmp_path / "alembic_cycle.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"

    # 1. Upgrade to head (7b2e9c4a1d5f)
    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        tables_head = set(inspector.get_table_names())
        assert "lead_comments" in tables_head
        assert "users" in tables_head

        user_cols_head = {col["name"] for col in inspector.get_columns("users")}
        assert "token_version" in user_cols_head

        comment_cols = {col["name"] for col in inspector.get_columns("lead_comments")}
        assert {"id", "lead_id", "author_id", "content", "created_at", "updated_at"} <= comment_cols

        comment_indexes = {idx["name"] for idx in inspector.get_indexes("lead_comments")}
        assert "ix_lead_comments_author_id" in comment_indexes
        assert "ix_lead_comments_lead_created_id" in comment_indexes
    finally:
        sync_engine.dispose()

    # 2. Downgrade one revision to prior head (34c66e321138)
    _run_alembic(async_url, "downgrade", "34c66e321138")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        tables_down = set(inspector.get_table_names())
        assert "lead_comments" not in tables_down

        user_cols_down = {col["name"] for col in inspector.get_columns("users")}
        assert "token_version" not in user_cols_down
    finally:
        sync_engine.dispose()

    # 3. Re-upgrade back to head cleanly
    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "lead_comments" in set(inspector.get_table_names())
        assert "token_version" in {col["name"] for col in inspector.get_columns("users")}
    finally:
        sync_engine.dispose()


def test_alembic_user_message_templates_reversibility(tmp_path: pathlib.Path):
    """Verify upgrade -> downgrade -> re-upgrade cycle for user_message_templates (d4e5f6a7b8c9)."""
    db_file = tmp_path / "alembic_templates.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "user_message_templates" in set(inspector.get_table_names())
        cols = {col["name"] for col in inspector.get_columns("user_message_templates")}
        assert {
            "id",
            "user_id",
            "channel",
            "name",
            "subject",
            "body",
            "created_at",
            "updated_at",
        } <= cols
        indexes = {idx["name"] for idx in inspector.get_indexes("user_message_templates")}
        assert "ix_user_message_templates_user_id" in indexes
        assert "ix_user_templates_user_channel_updated" in indexes
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "downgrade", "c3d4e5f6a7b8")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "user_message_templates" not in set(inspector.get_table_names())
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "user_message_templates" in set(inspector.get_table_names())
    finally:
        sync_engine.dispose()


def test_alembic_user_email_lists_reversibility(tmp_path: pathlib.Path):
    """Verify upgrade -> downgrade -> re-upgrade cycle for user_email_lists (e5f6a7b8c9d0)."""
    db_file = tmp_path / "alembic_email_lists.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "user_email_lists" in set(inspector.get_table_names())
        cols = {col["name"] for col in inspector.get_columns("user_email_lists")}
        assert {
            "id",
            "user_id",
            "name",
            "emails",
            "created_at",
            "updated_at",
        } <= cols
        indexes = {idx["name"] for idx in inspector.get_indexes("user_email_lists")}
        assert "ix_user_email_lists_user_id" in indexes
        assert "ix_user_email_lists_user_updated" in indexes
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "downgrade", "d4e5f6a7b8c9")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "user_email_lists" not in set(inspector.get_table_names())
        assert "user_message_templates" in set(inspector.get_table_names())
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "user_email_lists" in set(inspector.get_table_names())
    finally:
        sync_engine.dispose()


def test_alembic_sequential_ld_lead_code_migration(tmp_path: pathlib.Path):
    """Verify upgrade -> downgrade -> re-upgrade cycle for sequential LD[XXXX] backfill (f6a7b8c9d0e1)."""
    import re
    import uuid
    from datetime import datetime, timezone
    from sqlalchemy import text

    db_file = tmp_path / "alembic_lead_code_seq.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"

    # Upgrade to pre-sequential head and seed existing leads with legacy LD-YYMM-XXXXXX codes
    _run_alembic(async_url, "upgrade", "e5f6a7b8c9d0")

    user_id = str(uuid.uuid4())
    org1_id = str(uuid.uuid4())
    org2_id = str(uuid.uuid4())
    l1_id = str(uuid.uuid4())
    l2_id = str(uuid.uuid4())
    l3_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()
    earlier_iso = "2026-12-01T10:00:00+00:00"
    later_iso = "2026-12-02T10:00:00+00:00"

    sync_engine = create_engine(sync_url)
    try:
        with sync_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (id, name, email, password_hash, is_active, token_version, created_at, updated_at) "
                    "VALUES (:id, 'Admin', 'mig@example.com', 'hash', 1, 0, :ts, :ts)"
                ),
                {"id": user_id, "ts": now_iso},
            )
            for oid, name, slug in (
                (org1_id, "Org One", "org-one"),
                (org2_id, "Org Two", "org-two"),
            ):
                conn.execute(
                    text(
                        "INSERT INTO organizations (id, name, slug, created_at, updated_at) "
                        "VALUES (:id, :name, :slug, :ts, :ts)"
                    ),
                    {"id": oid, "name": name, "slug": slug, "ts": now_iso},
                )
            for lid, oid, code, fname, created in (
                (l1_id, org1_id, "LD-2612-AAA222", "First", earlier_iso),
                (l2_id, org1_id, "LD-2612-BBB333", "Second", later_iso),
                (l3_id, org2_id, "LD-2612-CCC444", "OtherOrg", earlier_iso),
            ):
                conn.execute(
                    text(
                        "INSERT INTO leads (id, lead_code, organization_id, owner_id, first_name, phone_1, status, created_at, updated_at) "
                        "VALUES (:id, :code, :oid, :uid, :fname, '+919900000001', 'New Leads', :created, :created)"
                    ),
                    {"id": lid, "code": code, "oid": oid, "uid": user_id, "fname": fname, "created": created},
                )
    finally:
        sync_engine.dispose()

    # 1. Upgrade to f6a7b8c9d0e1 (pre-single-system revision): sequential LD0001..LDXXXX per org
    _run_alembic(async_url, "upgrade", "f6a7b8c9d0e1")
    sync_engine = create_engine(sync_url)
    try:
        with sync_engine.connect() as conn:
            codes = dict(
                conn.execute(text("SELECT id, lead_code FROM leads")).fetchall()
            )
            assert codes[l1_id] == "LD0001"
            assert codes[l2_id] == "LD0002"
            assert codes[l3_id] == "LD0001"
    finally:
        sync_engine.dispose()

    # 2. Downgrade back to e5f6a7b8c9d0: restores LD-YYMM-XXXXXX codes
    _run_alembic(async_url, "downgrade", "e5f6a7b8c9d0")
    sync_engine = create_engine(sync_url)
    try:
        with sync_engine.connect() as conn:
            codes = dict(
                conn.execute(text("SELECT id, lead_code FROM leads")).fetchall()
            )
            for lid in (l1_id, l2_id, l3_id):
                assert re.fullmatch(r"LD-\d{4}-[2-9A-HJ-NP-Z]{6}", codes[lid])
    finally:
        sync_engine.dispose()

    # 3. Re-upgrade to f6a7b8c9d0e1 cleanly (two orgs cannot be upgraded to single-system head automatically)
    _run_alembic(async_url, "upgrade", "f6a7b8c9d0e1")
    sync_engine = create_engine(sync_url)
    try:
        with sync_engine.connect() as conn:
            codes = dict(
                conn.execute(text("SELECT id, lead_code FROM leads")).fetchall()
            )
            assert codes[l1_id] == "LD0001"
            assert codes[l2_id] == "LD0002"
            assert codes[l3_id] == "LD0001"
    finally:
        sync_engine.dispose()


def test_alembic_lead_payment_tracking_reversibility(tmp_path: pathlib.Path):
    """Verify upgrade -> downgrade -> re-upgrade cycle for lead payment tracking (a1b2c3d4e5f7)."""
    db_file = tmp_path / "alembic_payment.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"

    _run_alembic(async_url, "upgrade", "head")

    expected_cols = {
        "payment_status",
        "payment_paid_amount",
        "payment_remaining_amount",
        "payment_updated_at",
    }

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        cols = {col["name"] for col in inspector.get_columns("leads")}
        assert expected_cols <= cols
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "downgrade", "f6a7b8c9d0e1")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        cols_down = {col["name"] for col in inspector.get_columns("leads")}
        assert expected_cols.isdisjoint(cols_down)
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        cols_re = {col["name"] for col in inspector.get_columns("leads")}
        assert expected_cols <= cols_re
    finally:
        sync_engine.dispose()


def test_alembic_user_profile_and_org_icon_reversibility(tmp_path: pathlib.Path):
    """Verify upgrade -> downgrade -> re-upgrade cycle for user profile & org icon (b2c3d4e5f6a8)."""
    db_file = tmp_path / "alembic_profile_icon.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        user_cols = {col["name"] for col in inspector.get_columns("users")}
        org_cols = {col["name"] for col in inspector.get_columns("organizations")}
        assert {"phone", "avatar_url"} <= user_cols
        assert "icon_url" in org_cols
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "downgrade", "a1b2c3d4e5f7")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        user_cols_down = {col["name"] for col in inspector.get_columns("users")}
        org_cols_down = {col["name"] for col in inspector.get_columns("organizations")}
        assert {"phone", "avatar_url"}.isdisjoint(user_cols_down)
        assert "icon_url" not in org_cols_down
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        user_cols_re = {col["name"] for col in inspector.get_columns("users")}
        org_cols_re = {col["name"] for col in inspector.get_columns("organizations")}
        assert {"phone", "avatar_url"} <= user_cols_re
        assert "icon_url" in org_cols_re
    finally:
        sync_engine.dispose()


def test_alembic_single_system_migration_preserves_existing_data_and_downgrades(
    tmp_path: pathlib.Path,
):
    """Verify c4d5e6f7a8b9 upgrades a single-org database without data loss and downgrades cleanly."""
    import uuid
    from datetime import datetime, timezone
    from sqlalchemy import text

    db_file = tmp_path / "alembic_single_system_ok.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"

    _run_alembic(async_url, "upgrade", "b2c3d4e5f6a8")

    org_id = str(uuid.uuid4())
    admin_id = str(uuid.uuid4())
    member_id = str(uuid.uuid4())
    lead_id = str(uuid.uuid4())
    access_id = str(uuid.uuid4())
    activity_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    sync_engine = create_engine(sync_url)
    try:
        with sync_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO organizations (id, name, slug, icon_url, created_at, updated_at) "
                    "VALUES (:id, 'TrackEdge Academy', 'trackedge-academy', 'data:image/png;base64,ICON', :ts, :ts)"
                ),
                {"id": org_id, "ts": now_iso},
            )
            for uid, name, email in (
                (admin_id, "Admin User", "admin@example.com"),
                (member_id, "Member User", "member@example.com"),
            ):
                conn.execute(
                    text(
                        "INSERT INTO users (id, name, email, password_hash, is_active, token_version, created_at, updated_at) "
                        "VALUES (:id, :name, :email, 'hash', 1, 1, :ts, :ts)"
                    ),
                    {"id": uid, "name": name, "email": email, "ts": now_iso},
                )
            for uid, role in ((admin_id, "ADMIN"), (member_id, "MEMBER")):
                conn.execute(
                    text(
                        "INSERT INTO organization_memberships (id, organization_id, user_id, role, status, created_at) "
                        "VALUES (:id, :oid, :uid, :role, 'ACTIVE', :ts)"
                    ),
                    {"id": str(uuid.uuid4()), "oid": org_id, "uid": uid, "role": role, "ts": now_iso},
                )
            conn.execute(
                text(
                    "INSERT INTO leads (id, lead_code, organization_id, owner_id, first_name, phone_1, status, created_at, updated_at) "
                    "VALUES (:id, 'LD0001', :oid, :owner, 'Kabir', '+919900000001', 'New Leads', :ts, :ts)"
                ),
                {"id": lead_id, "oid": org_id, "owner": admin_id, "ts": now_iso},
            )
            conn.execute(
                text(
                    "INSERT INTO lead_access (id, lead_id, user_id, permission, granted_by_id, created_at) "
                    "VALUES (:id, :lid, :uid, 'EDIT', :by, :ts)"
                ),
                {"id": access_id, "lid": lead_id, "uid": member_id, "by": admin_id, "ts": now_iso},
            )
            conn.execute(
                text(
                    "INSERT INTO lead_activities (id, lead_id, actor_id, activity_type, description, created_at) "
                    "VALUES (:id, :lid, :actor, 'lead_created', 'Lead created', :ts)"
                ),
                {"id": activity_id, "lid": lead_id, "actor": admin_id, "ts": now_iso},
            )
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        org_cols = {col["name"] for col in inspector.get_columns("organizations")}
        assert "singleton_key" in org_cols
        with sync_engine.connect() as conn:
            org_row = conn.execute(
                text("SELECT slug, icon_url, singleton_key FROM organizations")
            ).fetchone()
            assert tuple(org_row) == ("trackedge-academy", "data:image/png;base64,ICON", 1)
            assert conn.execute(text("SELECT COUNT(*) FROM users")).scalar() == 2
            assert conn.execute(text("SELECT COUNT(*) FROM organization_memberships")).scalar() == 2
            assert conn.execute(text("SELECT COUNT(*) FROM leads")).scalar() == 1
            assert conn.execute(text("SELECT COUNT(*) FROM lead_access")).scalar() == 1
            assert conn.execute(text("SELECT COUNT(*) FROM lead_activities")).scalar() == 1
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "downgrade", "b2c3d4e5f6a8")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        org_cols_down = {col["name"] for col in inspector.get_columns("organizations")}
        assert "singleton_key" not in org_cols_down
        with sync_engine.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM leads")).scalar() == 1
    finally:
        sync_engine.dispose()


def test_alembic_single_system_migration_stops_safely_on_multiple_organizations(
    tmp_path: pathlib.Path,
):
    """Verify c4d5e6f7a8b9 refuses to migrate when >1 organization exists and leaves data intact."""
    import uuid
    from datetime import datetime, timezone
    from sqlalchemy import text

    db_file = tmp_path / "alembic_multi_org_stop.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"

    _run_alembic(async_url, "upgrade", "b2c3d4e5f6a8")
    now_iso = datetime.now(timezone.utc).isoformat()

    sync_engine = create_engine(sync_url)
    try:
        with sync_engine.begin() as conn:
            for name, slug in (("Org One", "org-one"), ("Org Two", "org-two")):
                conn.execute(
                    text(
                        "INSERT INTO organizations (id, name, slug, created_at, updated_at) "
                        "VALUES (:id, :name, :slug, :ts, :ts)"
                    ),
                    {"id": str(uuid.uuid4()), "name": name, "slug": slug, "ts": now_iso},
                )
    finally:
        sync_engine.dispose()

    env = os.environ.copy()
    env["DATABASE_URL"] = async_url
    result = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    combined = f"{result.stdout}\n{result.stderr}"
    assert "Single-system migration aborted safely: detected 2 organizations" in combined
    assert "org-one" in combined and "org-two" in combined

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        org_cols = {col["name"] for col in inspector.get_columns("organizations")}
        assert "singleton_key" not in org_cols
        with sync_engine.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM organizations")).scalar() == 2
            rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
            assert rev == "b2c3d4e5f6a8"
    finally:
        sync_engine.dispose()


def test_alembic_user_notifications_reversibility(tmp_path: pathlib.Path):
    """Verify upgrade -> downgrade -> re-upgrade cycle for user_notifications (d5e6f7a8b9c0)."""
    db_file = tmp_path / "alembic_notifications.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "user_notifications" in set(inspector.get_table_names())
        user_cols = {col["name"] for col in inspector.get_columns("users")}
        assert "notification_sound_muted" in user_cols
        notif_cols = {col["name"] for col in inspector.get_columns("user_notifications")}
        assert {
            "id",
            "organization_id",
            "user_id",
            "actor_id",
            "lead_id",
            "event_type",
            "title",
            "message",
            "lead_code",
            "is_read",
            "read_at",
            "dedupe_key",
            "created_at",
        } <= notif_cols
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "downgrade", "c4d5e6f7a8b9")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "user_notifications" not in set(inspector.get_table_names())
        user_cols_down = {col["name"] for col in inspector.get_columns("users")}
        assert "notification_sound_muted" not in user_cols_down
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "user_notifications" in set(inspector.get_table_names())
        assert "notification_sound_muted" in {col["name"] for col in inspector.get_columns("users")}
    finally:
        sync_engine.dispose()


def test_alembic_lead_service_name_reversibility(tmp_path: pathlib.Path):
    """Verify upgrade -> downgrade -> re-upgrade cycle for leads.service_name (e6f7a8b9c0d1)."""
    db_file = tmp_path / "alembic_service_name.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        cols = {col["name"] for col in inspector.get_columns("leads")}
        assert "service_name" in cols
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "downgrade", "d5e6f7a8b9c0")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        cols_down = {col["name"] for col in inspector.get_columns("leads")}
        assert "service_name" not in cols_down
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "service_name" in {col["name"] for col in inspector.get_columns("leads")}
    finally:
        sync_engine.dispose()


def test_alembic_shared_courses_catalog_reversibility(tmp_path: pathlib.Path):
    """Verify upgrade -> downgrade -> re-upgrade for shared courses table (f7a8b9c0d1e2)."""
    import uuid
    from datetime import datetime, timezone
    from sqlalchemy import text

    db_file = tmp_path / "alembic_courses_catalog.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"

    _run_alembic(async_url, "upgrade", "e6f7a8b9c0d1")

    sync_engine = create_engine(sync_url)
    try:
        now_iso = datetime.now(timezone.utc).isoformat()
        with sync_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO organizations (id, name, slug, created_at, updated_at) "
                    "VALUES (:id, 'TrackEdge Academy', 'trackedge-academy', :ts, :ts)"
                ),
                {"id": str(uuid.uuid4()), "ts": now_iso},
            )
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "courses" in set(inspector.get_table_names())
        with sync_engine.connect() as conn:
            seeded_count = conn.execute(text("SELECT COUNT(*) FROM courses")).scalar()
            assert seeded_count == 87
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "downgrade", "e6f7a8b9c0d1")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "courses" not in set(inspector.get_table_names())
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "courses" in set(inspector.get_table_names())
        with sync_engine.connect() as conn:
            assert conn.execute(text("SELECT COUNT(*) FROM courses")).scalar() == 87
    finally:
        sync_engine.dispose()


def test_alembic_lead_degree_field_backfill_and_reversibility(tmp_path: pathlib.Path):
    """Verify g8b9c0d1e2f3 adds degree_field, backfills legacy course+specialization cleanly, and downgrades."""
    import uuid
    from datetime import datetime, timezone
    from sqlalchemy import text

    db_file = tmp_path / "alembic_degree_field.db"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    sync_url = f"sqlite:///{db_file.as_posix()}"

    _run_alembic(async_url, "upgrade", "f7a8b9c0d1e2")

    org_id = str(uuid.uuid4())
    user_id = str(uuid.uuid4())
    both_lead_id = str(uuid.uuid4())
    course_only_id = str(uuid.uuid4())
    training_lead_id = str(uuid.uuid4())
    now_iso = datetime.now(timezone.utc).isoformat()

    sync_engine = create_engine(sync_url)
    try:
        with sync_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO organizations (id, name, slug, created_at, updated_at) "
                    "VALUES (:id, 'TrackEdge', 'trackedge', :ts, :ts)"
                ),
                {"id": org_id, "ts": now_iso},
            )
            conn.execute(
                text(
                    "INSERT INTO users (id, name, email, password_hash, is_active, token_version, created_at, updated_at) "
                    "VALUES (:id, 'Admin', 'adm@test.com', 'h', 1, 1, :ts, :ts)"
                ),
                {"id": user_id, "ts": now_iso},
            )
            conn.execute(
                text(
                    "INSERT INTO leads (id, organization_id, owner_id, first_name, phone_1, course, specialization, service_type, status, created_at, updated_at) "
                    "VALUES (:id, :oid, :uid, 'Ananya', '+919800000001', 'MBA', 'Finance', NULL, 'New Leads', :ts, :ts)"
                ),
                {"id": both_lead_id, "oid": org_id, "uid": user_id, "ts": now_iso},
            )
            conn.execute(
                text(
                    "INSERT INTO leads (id, organization_id, owner_id, first_name, phone_1, course, specialization, service_type, status, created_at, updated_at) "
                    "VALUES (:id, :oid, :uid, 'Vikram', '+919800000002', 'BTech', NULL, NULL, 'New Leads', :ts, :ts)"
                ),
                {"id": course_only_id, "oid": org_id, "uid": user_id, "ts": now_iso},
            )
            conn.execute(
                text(
                    "INSERT INTO leads (id, organization_id, owner_id, first_name, phone_1, course, specialization, service_type, status, created_at, updated_at) "
                    "VALUES (:id, :oid, :uid, 'Trainer', '+919800000003', 'Lean Six Sigma Black Belt', NULL, 'Training', 'New Leads', :ts, :ts)"
                ),
                {"id": training_lead_id, "oid": org_id, "uid": user_id, "ts": now_iso},
            )
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "degree_field" in {col["name"] for col in inspector.get_columns("leads")}
        with sync_engine.connect() as conn:
            both_val = conn.execute(
                text("SELECT degree_field FROM leads WHERE id = :id"), {"id": both_lead_id}
            ).scalar()
            course_only_val = conn.execute(
                text("SELECT degree_field FROM leads WHERE id = :id"), {"id": course_only_id}
            ).scalar()
            training_val = conn.execute(
                text("SELECT degree_field FROM leads WHERE id = :id"), {"id": training_lead_id}
            ).scalar()
            assert both_val == "MBA - Finance"
            assert course_only_val == "BTech"
            assert training_val is None
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "downgrade", "f7a8b9c0d1e2")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "degree_field" not in {col["name"] for col in inspector.get_columns("leads")}
    finally:
        sync_engine.dispose()

    _run_alembic(async_url, "upgrade", "head")

    sync_engine = create_engine(sync_url)
    try:
        inspector = inspect(sync_engine)
        assert "degree_field" in {col["name"] for col in inspector.get_columns("leads")}
    finally:
        sync_engine.dispose()
