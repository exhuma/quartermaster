"""Folders with kits, and spaces that have them as sources."""

from __future__ import annotations

import uuid
from collections.abc import Collection, Iterator, Mapping, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from purveyor.identity import Principal
from purveyor.runners.models import Runner
from purveyor.sources.models import Source
from purveyor.spaces.models import Member, Space
from purveyor.sync.delivery import Delivery, ListedFile
from purveyor.sync.models import Job, JobState
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_engine
from app.services.subscription_service import subscribe
from app.spaces.content import take_over
from app.spaces.library import Library
from app.spaces.runners import LIMITS, space_cipher
from tests.callers import reset_identity, set_identity

#: Who has every space of :class:`Spaces`, and reads it.
READER = "ada"

#: The name of a repository and its files.
type Repository = tuple[str, Mapping[str, bytes]]


def write_kit(
    root: Path,
    name: str,
    text: str = "do it well",
    versions: Sequence[str] = ("v1",),
    *,
    domains: Collection[str] = (),
) -> Path:
    """Write a kit whose title, gloss, summary and texts all say *text*, or
    replace it, and return its folder."""
    for version in versions:
        folder = root / name / version / "instructions"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "rules.md").write_text(f"## Rules\n\nAlways {text}.\n")
        (folder / "more.md").write_text(f"## More\n\nSometimes {text}.\n")
        (folder / "index.toml").write_text(
            f'summary = "How to {text}, {version}."\n'
            f"domains = {list(domains)}\n\n"
            f'[[sections]]\nfile = "rules.md"\ntitle = "Rules: {text}"\n'
            f'gloss = "When you {text}."\nalways_load = true\n\n'
            f'[[sections]]\nfile = "more.md"\ntitle = "More: {text}"\n'
            f'gloss = "Before you {text}."\nalways_load = false\n'
        )
    entries = "".join(
        f"## {v}\n\n### Added\n\n- {text} {v}\n\n" for v in versions
    )
    (root / name / "CHANGELOG.md").write_text(f"# Changelog\n\n{entries}")
    return root / name


def write_prompt(root: Path, name: str, text: str = "Do it well.") -> Path:
    """Write a prompt and return its file."""
    path = root / "prompts" / f"{name}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\ntitle: {name.title()}\ndescription: {text}\n---\n\n{text}\n"
    )
    return path


def files_in(folder: Path) -> dict[str, bytes]:
    """Return all files below *folder* by their path in it."""
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }


class Spaces:
    """
    Spaces that belong to :data:`READER`.

    A test writes files into the folder of a source, and :meth:`sync` delivers
    them as a runner does.
    """

    def __init__(self, root: Path) -> None:
        """
        :param root: Where the folders of the sources are.
        """
        self._root = root

    def folder(self, space: str = "crew", source: str = "kits") -> Path:
        """Return the folder that a source reads."""
        folder = self._root / space / source
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    def sync(
        self,
        space: str = "crew",
        source: str = "kits",
        *,
        files: Mapping[str, bytes] | None = None,
        repositories: Sequence[Repository] | None = None,
    ) -> list[dict[str, str]]:
        """
        Deliver the present files of a source, which is created if needed.

        :param files: Deliver these instead of those in :meth:`folder`.
        :param repositories: Deliver these instead of a single one.
        :returns: The problems of the sync.
        """
        if repositories is None:
            if files is None:
                files = files_in(self.folder(space, source))
            repositories = [("kits", files)]
        with transaction() as session:
            job_id = _deliver(
                session, _source(session, space, source), repositories
            )
        # A runner ends the sync in a transaction of its own as well.
        with transaction() as session:
            job = session.get_one(Job, job_id)
            runner = session.scalars(select(Runner)).one()
            Delivery(session, runner, LIMITS).succeed(
                job_id, 1, complete=True, problems=(), on_synced=take_over
            )
            return list(job.problems)

    def let(self, user: str, space: str, *permissions: str) -> None:
        """Give *user* exactly these permissions in a space."""
        with transaction() as session:
            space_id = session.scalars(
                select(Space.id).where(Space.slug == space)
            ).one()
            session.execute(
                delete(Member).where(
                    Member.space_id == space_id, Member.subject == user
                )
            )
            if permissions:
                session.add(
                    Member(
                        space_id=space_id,
                        subject=user,
                        display_name=user,
                        permissions=sorted(permissions),
                        joined_at=datetime.now(UTC),
                    )
                )

    def subscribe(
        self,
        space: str,
        provider: str,
        kits: Mapping[str, str | None] | None = None,
    ) -> None:
        """Let *space* take exactly these kits of *provider*, each with the
        major to hold it at; without any, everything it offers."""
        reader = Principal(subject=READER, display_name=READER)
        with transaction() as session:
            subscribe(
                Library(session, space_cipher(get_settings())),
                reader,
                space,
                provider,
                everything=kits is None,
                kits=kits or {},
            )


@contextmanager
def transaction() -> Iterator[Session]:
    engine = get_engine(get_settings().database_path)
    with Session(engine) as session, session.begin():
        yield session


def _source(session: Session, space: str, name: str) -> Source:
    """Return a source, created with its space if there is none."""
    library = Library(session, space_cipher(get_settings()))
    owner = Principal(subject=READER, display_name=READER)
    known = select(Space).where(Space.slug == space)
    if session.scalar(known) is None:
        library.spaces.create(owner, slug=space, name=space)
    for source in library.sources.list(owner, space):
        if source.name == name:
            return source
    return library.sources.add(
        owner, space, name=name, adapter="folder", settings={"folder": name}
    )


def _deliver(
    session: Session, source: Source, repositories: Sequence[Repository]
) -> uuid.UUID:
    now = datetime.now(UTC)
    runner = session.scalar(select(Runner))
    if runner is None:
        runner = Runner(name="Tests", token_hash="none", created_at=now)
        session.add(runner)
    session.execute(delete(Job).where(Job.source_id == source.id))
    session.flush()
    job = Job(
        source_id=source.id,
        state=JobState.RUNNING,
        attempt=1,
        runner_id=runner.id,
        lease_until=now + timedelta(minutes=5),
        created_at=now,
    )
    session.add(job)
    session.flush()
    delivery = Delivery(session, runner, LIMITS)
    for key, (name, files) in enumerate(repositories):
        listed = [
            ListedFile(path=path, version=str(now), size=len(content))
            for path, content in files.items()
        ]
        delivery.list_files(
            job.id, 1, key=str(key), name=name, revision=str(now), files=listed
        )
        for path, content in files.items():
            delivery.store(job.id, 1, key=str(key), path=path, content=content)
    return job.id


@contextmanager
def signed_in(user: str = READER, *roles: str, **claims: Any) -> Iterator[None]:
    """Run the block as *user*, who holds *roles*."""
    token = set_identity(user, user, claims, roles)
    try:
        yield
    finally:
        reset_identity(token)
