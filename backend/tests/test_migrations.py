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

    # 1. Upgrade to head (f6a7b8c9d0e1): sequential LD0001..LDXXXX per org
    _run_alembic(async_url, "upgrade", "head")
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

    # 3. Re-upgrade to head cleanly
    _run_alembic(async_url, "upgrade", "head")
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
