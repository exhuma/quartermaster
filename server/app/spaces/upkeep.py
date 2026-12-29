"""
Work that keeps requests fast, done beside them when the server starts and
after each sync: old folders of sources go, and new kits get their embeddings.
"""

from __future__ import annotations

import logging
import threading

from sqlalchemy.orm import Session

from app import embeddings
from app.catalog_totals import whole_catalog
from app.config import get_settings
from app.database import get_engine
from app.spaces.content import prune

logger = logging.getLogger(__name__)

# One at a time: two would embed the same texts.
_one = threading.Lock()


def start_upkeep() -> threading.Thread:
    """
    Do the work in a thread of its own.

    Never in a pool of threads that serve requests: the priority of the thread
    is lowered (``app.embeddings._apply_warmup_niceness``), which cannot be
    undone.
    """
    thread = threading.Thread(target=_work, name="upkeep", daemon=True)
    thread.start()
    return thread


def _work() -> None:
    """Failures are logged only: kits are served without all of this."""
    with _one:
        try:
            settings = get_settings()
            with Session(get_engine(settings.database_path)) as session:
                prune(session)
            if embeddings.warm_up(settings, whole_catalog()):
                logger.info("kit embeddings are up to date")
        except Exception:  # noqa: BLE001 - see above
            logger.warning("upkeep of the kits failed", exc_info=True)
