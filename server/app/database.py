"""
The application's SQLite database (``QM_DATABASE_PATH``).

It holds what must outlive a restart and is not a kit: today the tables of
the libraries ``turnstile`` (sign-in) and ``purveyor`` (spaces), which create
and migrate them themselves.
The figures of the Metrics page have a file of their own
(:mod:`app.observability.local_store`).
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import purveyor.migrate
import turnstile.migrate
from sqlalchemy import Engine
from turnstile.database import make_engine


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
    turnstile.migrate.upgrade(get_engine(path))
    purveyor.migrate.upgrade(get_engine(path))
