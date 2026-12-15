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
