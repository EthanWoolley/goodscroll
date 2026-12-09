"""Alembic and the models must agree, and old single-user data must survive."""

import uuid
from datetime import datetime, timezone

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from conftest import SYNC_URL, reset_schema, run_migrations
from sqlalchemy import create_engine, text

from backend.db.models import Base
from backend.db.session import engine as app_engine


def test_models_match_migrations():
    engine = create_engine(SYNC_URL)
    with engine.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    engine.dispose()
    assert diff == []


async def test_legacy_single_user_data_is_kept():
    await app_engine.dispose()  # pooled connections would point at the old tables
    reset_schema()
    run_migrations("a1b2c3d4e5f6")
    engine = create_engine(SYNC_URL)
    now = datetime.now(timezone.utc)
    project_id, card_id = uuid.uuid4(), uuid.uuid4()
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO projects (id, title, description, project_type, created_at) "
                "VALUES (:id, 'Old project', 'Desc', 'creating', :now)"
            ),
            {"id": project_id, "now": now},
        )
        conn.execute(
            text(
                "INSERT INTO cards (id, project_id, type, question, created_at) "
                "VALUES (:id, :pid, 'open_ended', 'Why?', :now)"
            ),
            {"id": card_id, "pid": project_id, "now": now},
        )
        conn.execute(
            text(
                "INSERT INTO answers (id, card_id, project_id, answer, created_at) "
                "VALUES (:id, :cid, :pid, 'Because.', :now)"
            ),
            {"id": uuid.uuid4(), "cid": card_id, "pid": project_id, "now": now},
        )
        conn.execute(
            text(
                "INSERT INTO user_interests (id, interests, updated_at) "
                "VALUES ('default_user', ARRAY['Science'], :now)"
            ),
            {"now": now},
        )
        conn.execute(
            text(
                "INSERT INTO rss_feeds (id, url, created_at) "
                "VALUES (:id, 'https://x.example', :now)"
            ),
            {"id": uuid.uuid4(), "now": now},
        )

    run_migrations("head")

    with engine.connect() as conn:
        owner = conn.execute(
            text("SELECT id FROM users WHERE email = 'legacy@goodscroll.invalid'")
        ).scalar_one()
        project = conn.execute(
            text("SELECT user_id, status FROM projects WHERE id = :id"), {"id": project_id}
        ).one()
        assert project.user_id == owner
        assert project.status == "active"
        assert conn.execute(text("SELECT user_id FROM user_interests")).scalar_one() == owner
        assert conn.execute(text("SELECT user_id FROM rss_feeds")).scalar_one() == owner
        assert conn.execute(text("SELECT count(*) FROM answers")).scalar_one() == 1
        # The legacy account can't be signed into.
        assert (
            conn.execute(
                text("SELECT password_hash FROM users WHERE id = :id"), {"id": owner}
            ).scalar_one()
            == "!"
        )
    engine.dispose()


def test_fresh_database_gets_no_legacy_user():
    reset_schema()
    run_migrations("head")
    engine = create_engine(SYNC_URL)
    with engine.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM users")).scalar_one() == 0
    engine.dispose()
