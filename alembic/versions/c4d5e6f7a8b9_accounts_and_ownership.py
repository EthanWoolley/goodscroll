"""accounts_and_ownership

Adds user accounts and gives every row an owner. Also adds saved items,
generated documents, project status and cascading deletes.

Rows that existed before accounts (single-user installs) are given to a
placeholder user, `legacy@goodscroll.invalid`, which cannot sign in. Move them
to a real account with `scripts/claim_legacy_data.py`.

Revision ID: c4d5e6f7a8b9
Revises: a1b2c3d4e5f6
Create Date: 2026-12-02

"""
import uuid
from collections.abc import Sequence
from datetime import datetime, timezone

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision: str = "c4d5e6f7a8b9"
down_revision: str | Sequence[str] | None = "a1b2c3d4e5f6"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LEGACY_EMAIL = "legacy@goodscroll.invalid"
TZ = sa.DateTime(timezone=True)

# Tables that get a direct user_id column, and whose old rows need an owner.
OWNED_TABLES = ["projects", "rss_feeds", "wikipedia_shown", "wiki_interest_cards"]

# Existing foreign keys to rebuild with ON DELETE CASCADE: (table, column, target).
CASCADE_FKS = [
    ("cards", "project_id", "projects"),
    ("answers", "card_id", "cards"),
    ("answers", "project_id", "projects"),
    ("flashcard_responses", "card_id", "cards"),
    ("flashcard_responses", "project_id", "projects"),
    ("project_keywords", "project_id", "projects"),
    ("project_context_overrides", "project_id", "projects"),
    ("wiki_interest_answers", "card_id", "wiki_interest_cards"),
]


def _has_rows(conn, table: str) -> bool:
    return conn.execute(sa.text(f"SELECT 1 FROM {table} LIMIT 1")).first() is not None


def _user_fk(table: str) -> None:
    op.create_foreign_key(
        f"{table}_user_id_fkey", table, "users", ["user_id"], ["id"], ondelete="CASCADE"
    )


def upgrade() -> None:
    conn = op.get_bind()

    # --- accounts -----------------------------------------------------------
    op.create_table(
        "users",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.Text(), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("ai_consent_at", TZ, nullable=True),
        sa.Column("onboarded_at", TZ, nullable=True),
        sa.Column("created_at", TZ, nullable=False),
    )
    op.create_table(
        "auth_sessions",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("expires_at", TZ, nullable=False),
        sa.Column("last_used_at", TZ, nullable=False),
    )
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_table(
        "password_reset_codes",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("code_hash", sa.Text(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("expires_at", TZ, nullable=False),
        sa.Column("used_at", TZ, nullable=True),
    )
    op.create_index("ix_password_reset_codes_user_id", "password_reset_codes", ["user_id"])

    # --- placeholder owner for pre-account rows --------------------------------
    legacy_tables = OWNED_TABLES + ["user_interests", "wiki_category_reads"]
    legacy_id = None
    if any(_has_rows(conn, t) for t in legacy_tables):
        legacy_id = uuid.uuid4()
        conn.execute(
            sa.text(
                "INSERT INTO users (id, email, password_hash, created_at) "
                "VALUES (:id, :email, '!', :now)"
            ),
            {"id": legacy_id, "email": LEGACY_EMAIL, "now": datetime.now(timezone.utc)},
        )

    def backfill(table: str, column: str = "user_id") -> None:
        if legacy_id is not None:
            conn.execute(sa.text(f"UPDATE {table} SET {column} = :uid"), {"uid": legacy_id})

    # --- user_id on directly owned tables ---------------------------------------
    for table in OWNED_TABLES:
        op.add_column(table, sa.Column("user_id", UUID(as_uuid=True), nullable=True))
        backfill(table)
        op.alter_column(table, "user_id", nullable=False)
        _user_fk(table)
        op.create_index(f"ix_{table}_user_id", table, ["user_id"])

    # rss_feeds: URLs are unique per user now, not globally.
    op.drop_constraint("rss_feeds_url_key", "rss_feeds", type_="unique")
    op.create_unique_constraint("uq_rss_feeds_user_url", "rss_feeds", ["user_id", "url"])
    op.add_column("rss_feeds", sa.Column("title", sa.Text(), nullable=True))

    # user_interests: keyed by a text id ("default_user") before; now by user.
    op.add_column("user_interests", sa.Column("user_id", UUID(as_uuid=True), nullable=True))
    if legacy_id is not None:
        # Only one row ever existed in single-user installs; keep the newest.
        conn.execute(
            sa.text(
                "DELETE FROM user_interests WHERE id <> "
                "(SELECT id FROM user_interests ORDER BY updated_at DESC LIMIT 1)"
            )
        )
    backfill("user_interests")
    op.drop_constraint("user_interests_pkey", "user_interests", type_="primary")
    op.drop_column("user_interests", "id")
    op.alter_column("user_interests", "user_id", nullable=False)
    op.create_primary_key("user_interests_pkey", "user_interests", ["user_id"])
    _user_fk("user_interests")

    # wiki_category_reads: user_id was text, now a uuid.
    op.drop_constraint("wiki_category_reads_pkey", "wiki_category_reads", type_="primary")
    op.drop_column("wiki_category_reads", "user_id")
    op.add_column(
        "wiki_category_reads", sa.Column("user_id", UUID(as_uuid=True), nullable=True)
    )
    backfill("wiki_category_reads")
    op.alter_column("wiki_category_reads", "user_id", nullable=False)
    op.create_primary_key(
        "wiki_category_reads_pkey", "wiki_category_reads", ["user_id", "category_title"]
    )
    _user_fk("wiki_category_reads")

    # flashcard_responses: owner comes through the project now.
    op.drop_column("flashcard_responses", "user_id")

    # --- project status and extra fields -------------------------------------
    op.add_column("projects", sa.Column("known_tasks", sa.Text(), nullable=True))
    op.add_column(
        "projects",
        sa.Column("status", sa.Text(), nullable=False, server_default="active"),
    )
    op.alter_column("projects", "status", server_default=None)
    op.add_column("projects", sa.Column("last_error", sa.Text(), nullable=True))
    op.add_column("projects", sa.Column("completed_at", TZ, nullable=True))
    op.add_column("projects", sa.Column("completion_dismissed_at", TZ, nullable=True))

    op.add_column("cards", sa.Column("source_url", sa.Text(), nullable=True))
    op.create_index("ix_cards_project_status", "cards", ["project_id", "status"])

    # --- cascading deletes ------------------------------------------------------
    inspector = sa.inspect(conn)
    for table, column, target in CASCADE_FKS:
        for fk in inspector.get_foreign_keys(table):
            if fk["constrained_columns"] == [column]:
                op.drop_constraint(fk["name"], table, type_="foreignkey")
        op.create_foreign_key(
            f"{table}_{column}_fkey", table, target, [column], ["id"], ondelete="CASCADE"
        )
    op.create_index("ix_answers_card_id", "answers", ["card_id"])
    op.create_index("ix_answers_project_id", "answers", ["project_id"])
    op.create_index("ix_flashcard_responses_card_id", "flashcard_responses", ["card_id"])
    op.create_index(
        "ix_flashcard_responses_project_id", "flashcard_responses", ["project_id"]
    )

    # --- new tables ---------------------------------------------------------------
    op.create_table(
        "project_documents",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
    )
    op.create_index("ix_project_documents_project_id", "project_documents", ["project_id"])

    op.create_table(
        "saved_items",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("item_type", sa.Text(), nullable=False),
        sa.Column("ref_id", sa.Text(), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.UniqueConstraint("user_id", "item_type", "ref_id", name="uq_saved_items_ref"),
    )
    op.create_index("ix_saved_items_user_id", "saved_items", ["user_id"])


def downgrade() -> None:
    raise RuntimeError(
        "accounts_and_ownership cannot be reversed without losing who owns what. "
        "Restore a database backup taken before the upgrade instead."
    )
