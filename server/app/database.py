"""
The application's SQLite database (``QM_DATABASE_PATH``).

It holds what must outlive a restart: the tables of the libraries
``turnstile`` (sign-in) and ``purveyor`` (spaces and the files of their
sources), which create and migrate them themselves, and those of this
application, whose models have the base class :class:`Base`. Their migrations
are in ``app/migrations`` and can refer to the tables of the libraries.
The figures of the Metrics page have a file of their own
(:mod:`app.observability.local_store`).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import purveyor.migrate
import turnstile.migrate
from alembic import command
from alembic.config import Config
from sqlalchemy import Engine
from sqlalchemy.orm import DeclarativeBase
from turnstile.database import make_engine


class Base(DeclarativeBase):
    """Base class of the application's own tables."""


@lru_cache
def get_engine(path: Path) -> Engine:
    """
    Return the engine for the database at *path*, without opening it.

    :param path: The database file.
    """
    return make_engine(f"sqlite:///{path}")


def prepare_database(path: Path) -> None:
    """
    Create the database at *path*, or bring it to the newest version.

    :param path: The database file; its folder is created as well.
    :raises OSError: If the folder cannot be created.
    :raises sqlalchemy.exc.OperationalError: If the file cannot be used.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.touch(mode=0o600)  # It has sessions; SQLite would let others read it.
    turnstile.migrate.upgrade(get_engine(path))
    purveyor.migrate.upgrade(get_engine(path))
    _upgrade_own_tables(get_engine(path))


def _upgrade_own_tables(engine: Engine) -> None:
    config = Config()
    config.set_main_option("script_location", "app:migrations")
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
