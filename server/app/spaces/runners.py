"""
How runners reach this server, and the runner that comes with it.

Runners are programs of the library ``purveyor``. They ask for work over HTTP
(:data:`app.spaces.RUNNER_PREFIX`), read the sources of spaces and deliver
their files, which the library keeps in the database.
"""

from __future__ import annotations

import contextlib
import json
import logging
import tempfile
import tomllib
from collections.abc import Iterable, Iterator
from pathlib import Path

from fastapi import FastAPI
from purveyor.builtin import BuiltInRunner
from purveyor.cipher import Cipher
from purveyor.sources.models import Source
from purveyor.sync.delivery import Limits, Problem
from purveyor.web import RunnerApi, add_error_handler, runner_router
from purveyor.worker.config import ConfigError
from sqlalchemy import event
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.database import get_engine
from app.keys import derived_key
from app.skills.generate import MAX_SKILL_BYTES
from app.spaces import RUNNER_PREFIX
from app.spaces.content import take_over
from app.spaces.upkeep import start_upkeep

logger = logging.getLogger(__name__)

#: What a repository of kits and prompts consists of. A kit may lie in any
#: folder, and a source may name a folder as its start.
KIT_FILES = (
    "**/v[0-9]*/instructions/*",
    "**/v[0-9]*/scripts/*",
    "**/v[0-9]*/assets/*",
    # Beside the majors of a kit, so never at the root of the repository.
    "**/*/CHANGELOG.md",
    "**/*/applicability.json",
    "**/prompts/*.md",
    "**/catalog.toml",
    "**/eval-cases.yaml",
)

#: Editors and tools leave these behind, and no kit serves them.
HIDDEN_FILES = ("**/.*", "**/.*/**")

#: A single file may be as large as everything a kit can serve together. Each
#: server process has the text of a whole source in memory.
LIMITS = Limits(file_bytes=MAX_SKILL_BYTES, total_bytes=50 * 1024 * 1024)

#: The short name of the space for ``QM_KITS_ROOT``.
KITS_ROOT_SPACE = "default"

#: What the built-in runner calls that folder.
KITS_ROOT_FOLDER = "QM_KITS_ROOT"


class RunnerConfigurationError(ValueError):
    """Raised at startup when the built-in runner cannot work like this."""


def space_cipher(settings: Settings) -> Cipher:
    """Return what encrypts the access tokens of sources."""
    return Cipher(derived_key(settings.encryption_key, "purveyor"))


def _on_synced(session: Session, source: Source) -> Iterable[Problem]:
    """Serve the new files from the end of the transaction on."""
    problems = take_over(session, source)
    event.listen(
        session, "after_commit", lambda _session: start_upkeep(), once=True
    )
    return problems


def runner_app(settings: Settings) -> FastAPI:
    """
    Build the interface for runners.

    It is an application of its own, because its errors have the format of the
    library and not that of the REST API.

    :param settings: Application settings.
    """
    application = FastAPI(openapi_url=None)
    api = RunnerApi(
        sessions=sessionmaker(get_engine(settings.database_path)),
        cipher=space_cipher(settings),
        include=KIT_FILES,
        exclude=HIDDEN_FILES,
        limits=LIMITS,
        on_synced=_on_synced,
    )
    application.include_router(runner_router(api))
    add_error_handler(application)
    return application


@contextlib.contextmanager
def built_in_runner(settings: Settings) -> Iterator[None]:
    """
    Keep the built-in runner going, if ``QM_BUILT_IN_RUNNER`` is on.

    Each worker process of the server starts one. They share one entry in the
    list of runners, and the work.

    :param settings: Application settings.
    :raises RunnerConfigurationError: If ``QM_RUNNER_CONFIG`` is wrong.
    """
    if not settings.built_in_runner:
        yield
        return
    with _configuration(settings) as config:
        try:
            runner = BuiltInRunner(
                sessionmaker(get_engine(settings.database_path)),
                space_cipher(settings),
                f"http://127.0.0.1:{settings.serve_port}{RUNNER_PREFIX}",
                config=config,
            )
        except ConfigError as exc:
            raise RunnerConfigurationError(f"QM_RUNNER_CONFIG: {exc}") from exc
        with runner:
            logger.info("Built-in runner started")
            yield


@contextlib.contextmanager
def _configuration(settings: Settings) -> Iterator[Path | None]:
    """
    Give the built-in runner its configuration file, if it needs one.

    The runner takes own certificate authorities from its configuration only.
    So ``QM_EXTRA_CA_CERTS`` reaches it through a copy that names them, unless
    the operator's configuration has a ``ca_file``. The folder of
    ``QM_KITS_ROOT`` gets there in the same way.
    """
    given = settings.runner_config
    try:
        text = given.read_text(encoding="utf-8") if given else ""
        names_own = "ca_file" in tomllib.loads(text)
    except (OSError, ValueError) as exc:
        raise RunnerConfigurationError(f"QM_RUNNER_CONFIG: {exc}") from exc
    if settings.kits_root:
        # A string in JSON is one in TOML as well.
        text += (
            f"\n[folders.{KITS_ROOT_FOLDER}]\n"
            f"path = {json.dumps(str(settings.kits_root))}\n"
            f'spaces = ["{KITS_ROOT_SPACE}"]\n'
        )
    needs_certificates = settings.extra_ca_certs and not names_own
    if not needs_certificates and not settings.kits_root:
        yield given
        return
    with tempfile.TemporaryDirectory(prefix="quartermaster-runner-") as folder:
        if needs_certificates:
            bundle = Path(folder, "ca.pem")
            bundle.write_text(_certificates(settings.extra_ca_certs))
            text = f'ca_file = "{bundle}"\n{text}'
        config = Path(folder, "runner.toml")
        config.write_text(text, encoding="utf-8")
        yield config


def _certificates(paths: Iterable[Path]) -> str:
    """Join PEM files, and those in folders, into one text."""
    files = [
        file
        for path in paths
        for file in (sorted(path.iterdir()) if path.is_dir() else [path])
        if file == path or file.suffix in {".pem", ".crt"}
    ]
    return "\n".join(file.read_text(encoding="utf-8") for file in files)
