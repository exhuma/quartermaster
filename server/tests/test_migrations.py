"""
Tests for the application's own tables beside those of the libraries.
"""

import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from purveyor.spaces.models import Space
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import Base, get_engine, prepare_database
from app.spaces.subscriptions import Subscription


def _is_ours(name: str | None, kind: str, _parents: Any) -> bool:
    return kind != "table" or not (name or "").startswith(
        ("turnstile_", "purveyor_")
    )


def test_the_migrations_create_what_the_models_describe(
    tmp_path: Path,
) -> None:
    """Ensure no difference is left between the tables and their models.

    A failure lists what a new migration has to do."""
    prepare_database(tmp_path / "db")
    with get_engine(tmp_path / "db").connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={
                "include_name": _is_ours,
                "version_table": "quartermaster_version",
            },
        )
        assert compare_metadata(context, Base.metadata) == []
        assert "subscription" in Base.metadata.tables


def test_only_the_owner_can_read_a_new_database(tmp_path: Path) -> None:
    """Ensure other users of the machine get no sessions from the file."""
    prepare_database(tmp_path / "db")
    assert (tmp_path / "db").stat().st_mode & 0o777 == 0o600


def test_a_restart_keeps_what_is_stored(tmp_path: Path) -> None:
    """Ensure preparing a database again changes nothing in it, and the
    subscriptions of a space go with it."""
    path = tmp_path / "db"
    prepare_database(path)
    with Session(get_engine(path)) as session, session.begin():
        space = Space(
            id=uuid.uuid4(), slug="a", name="A", created_at=datetime.now(UTC)
        )
        session.add(space)
        session.flush()
        session.add(
            Subscription(
                space_id=space.id,
                provider="b",
                everything=False,
                kits={"ux": "v1", "tone": None},
            )
        )

    prepare_database(path)
    with Session(get_engine(path)) as session, session.begin():
        stored = session.scalars(select(Subscription)).one()
        assert stored.kits == {"ux": "v1", "tone": None}
        session.delete(session.scalars(select(Space)).one())
    with Session(get_engine(path)) as session:
        assert session.scalars(select(Subscription)).all() == []
