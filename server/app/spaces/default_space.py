"""
The space that ``QM_KITS_ROOT`` creates, for a server with one catalog.

Everybody who can sign in gets its kits, and admins manage it. It is a space
like any other: they can add sources, unlink :data:`EVERYBODY` or delete it.
It is created once, so what they change stays.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from purveyor.errors import ConflictError
from purveyor.identity import Principal
from purveyor.spaces.service import MANAGE
from sqlalchemy.orm import sessionmaker

from app.config import Settings
from app.database import get_engine
from app.identity import EVERYBODY
from app.spaces import KITS_ROOT_SPACE, READ
from app.spaces.library import Library
from app.spaces.runners import KITS_ROOT_FOLDER

logger = logging.getLogger(__name__)


def create_default_space(settings: Settings) -> None:
    """
    Create the space for ``QM_KITS_ROOT``, unless its short name is or was in
    use: a deleted space does not come back.

    :param settings: Application settings.
    """
    if settings.kits_root is None:
        return
    # The library wants a person who creates a space. This one leaves it again.
    server = Principal(
        subject="quartermaster", display_name="Quartermaster", is_admin=True
    )
    sessions = sessionmaker(get_engine(settings.database_path))
    with sessions.begin() as session:
        library = Library(session, settings)
        try:
            library.spaces.create(server, slug=KITS_ROOT_SPACE, name="Default")
        except ConflictError as exc:
            logger.info("No new space for QM_KITS_ROOT: %s", exc)
            return
        library.sources.add(
            server,
            KITS_ROOT_SPACE,
            name="QM_KITS_ROOT",
            adapter="folder",
            settings={"folder": KITS_ROOT_FOLDER},
            interval=timedelta(minutes=1),
        )
        for role, permission in (
            (EVERYBODY, READ),
            (settings.admin_role, MANAGE),
        ):
            library.spaces.link_role(
                server, KITS_ROOT_SPACE, role, [permission]
            )
        library.spaces.remove_member(server, KITS_ROOT_SPACE, server.subject)


__all__ = ["create_default_space"]
