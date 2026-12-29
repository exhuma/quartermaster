"""
The kits and prompts of spaces, as folders to read them from.

The files of a source are in the database. Kits are read from folders, so each
state of a source is unpacked into a folder of its own below
``<data folder>/content``, named after what is in it. Such a folder appears
complete or not at all, and never changes afterwards.

Which folder a source has now is not written down anywhere: it follows from
the files the database holds. So a sync replaces all of them at once, for every
worker process, when its transaction ends, and a failed one replaces nothing.
A request finds out what the caller may read, and from which folders, in one
transaction. A deleted source or a lost permission counts from the next one on.

The folders are a cache. One that is missing is unpacked again, and one that no
source has any more is deleted a while later (:func:`prune`), when no request
can still be reading it.
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import logging
import os
import shutil
import tempfile
import time
import uuid
from collections.abc import Collection as SomeOf
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from purveyor.identity import Principal
from purveyor.paths import checked_path
from purveyor.sources.models import Source
from purveyor.spaces.models import Space
from purveyor.spaces.service import SpaceService
from purveyor.sync.content import files
from purveyor.sync.delivery import Problem
from purveyor.sync.models import Collection, File
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog_folder import CatalogFolder, SpaceCatalog
from app.config import get_settings
from app.spaces import POLICY, READ

logger = logging.getLogger(__name__)

#: How long a folder stays that no source has any more. Much longer than any
#: request takes.
_KEPT_SECONDS = 3600

#: A file name that this file system, or another file of the source, makes
#: impossible. It is a problem of the source. Everything else, such as a full
#: disk, is one of the server and ends the sync.
_IMPOSSIBLE = {
    errno.ENAMETOOLONG,
    errno.EEXIST,
    errno.EISDIR,
    errno.ENOTDIR,
    errno.EINVAL,
    errno.EILSEQ,
}


@dataclass(frozen=True)
class SourceContent:
    """
    The present files of a source.

    :param folder: The folder that holds them: one numbered folder for each
        repository.
    :param repositories: The names of the repositories, in that order.
    """

    folder: Path
    repositories: tuple[str, ...]

    def located(self, problem: Problem) -> Problem:
        """Return *problem* with the path of its file in the repository, for
        those who don't know our folders."""
        number, _, path = problem.subject.partition("/")
        if not number:
            return problem
        if len(self.repositories) > 1:
            path = f"{self.repositories[int(number)]}: {path}"
        return Problem(code=problem.code, message=problem.message, subject=path)


def visible_spaces(
    session: Session, principal: Principal
) -> dict[str, SpaceCatalog]:
    """
    Return what *principal* may read, by the address of the space.
    """
    visible = SpaceService(session, POLICY).visible(principal)
    return _catalogs(
        session,
        [space for space, permissions in visible if READ in permissions],
    )


def all_spaces(session: Session) -> dict[str, SpaceCatalog]:
    """
    Return what all spaces hold. For totals and caches only, never for the
    answer to a caller.
    """
    return _catalogs(session, session.scalars(select(Space)).all())


def _catalogs(
    session: Session, spaces: Sequence[Space]
) -> dict[str, SpaceCatalog]:
    contents = source_contents(session, [space.id for space in spaces])
    return {
        space.slug: _space_catalog(
            tuple(c.folder for c in contents[space.id].values())
        )
        for space in spaces
    }


@lru_cache(maxsize=1024)
def _space_catalog(folders: tuple[Path, ...]) -> SpaceCatalog:
    """Return the catalog of folders that never change. It keeps what it
    reads, so kits are parsed once and not for each request."""
    return SpaceCatalog([_folder_catalog(folder) for folder in folders])


@lru_cache(maxsize=1024)
def _folder_catalog(folder: Path) -> CatalogFolder:
    return CatalogFolder(folder)


def source_contents(
    session: Session, space_ids: SomeOf[uuid.UUID]
) -> dict[uuid.UUID, dict[uuid.UUID, SourceContent]]:
    """
    Return the present files of all sources of some spaces.

    :returns: The contents by source and space, the first source first. A
        source without a successful sync is left out.
    """
    rows = session.execute(
        select(Source.space_id, Source.id, Collection.id, Collection.name)
        .join(Collection, Collection.source_id == Source.id)
        .where(Source.space_id.in_(space_ids), Collection.job_id.is_(None))
        .order_by(Source.position, Source.id, Collection.name, Collection.id)
    )
    sources: dict[tuple[uuid.UUID, uuid.UUID], dict[uuid.UUID, str]] = {}
    for space_id, source_id, collection_id, name in rows:
        sources.setdefault((space_id, source_id), {})[collection_id] = name
    found: dict[uuid.UUID, dict[uuid.UUID, SourceContent]] = {
        space_id: {} for space_id in space_ids
    }
    for (space_id, source_id), collections in sources.items():
        found[space_id][source_id] = _content(session, source_id, collections)
    return found


def _content(
    session: Session, source_id: uuid.UUID, collections: Mapping[uuid.UUID, str]
) -> SourceContent:
    folder = _root() / _digest(session, tuple(collections))
    if not folder.is_dir():
        _unpack(session, source_id, folder)
    return SourceContent(folder, tuple(dict.fromkeys(collections.values())))


def take_over(session: Session, source: Source) -> list[Problem]:
    """
    Unpack the files a sync brought, and say what is wrong with them.

    It runs in the transaction of the sync, which makes them the present ones.

    :param session: The session of the sync.
    :param source: The source.
    :returns: The problems of the files themselves. What depends on the other
        sources of the space is found out by :func:`shared_problems`.
    """
    contents = source_contents(session, [source.space_id])[source.space_id]
    content = contents.get(source.id)
    if content is None:
        return []
    return [
        *_not_unpacked(session, source.id, content),
        *map(content.located, _folder_catalog(content.folder).problems),
    ]


def shared_problems(
    session: Session, space_id: uuid.UUID
) -> dict[uuid.UUID, list[Problem]]:
    """
    Return the problems the sources of a space have with each other.

    They are found out when they are asked for: a sync of one source can
    cause or solve those of another.
    """
    contents = source_contents(session, [space_id])[space_id]
    catalog = _space_catalog(tuple(c.folder for c in contents.values()))
    return {
        source_id: [content.located(problem) for problem in problems]
        for (source_id, content), problems in zip(
            contents.items(), catalog.problems, strict=True
        )
    }


def prune(session: Session) -> None:
    """
    Delete the folders that no source has had for a while.

    The time counts from when that is noticed first, which a file beside the
    folder remembers.
    """
    used = {content.folder.name for content in _all_contents(session)}
    root = _root()
    if not root.is_dir():
        return
    for folder in root.iterdir():
        if folder.suffix == ".unused":
            continue
        mark = root / f"{folder.name}.unused"
        with contextlib.suppress(FileNotFoundError):  # another worker's turn
            if folder.name in used:
                mark.unlink()
            elif not mark.exists():
                mark.touch()
            elif time.time() - mark.stat().st_mtime > _KEPT_SECONDS:
                mark.unlink()
                # A source may need the name again before all is deleted.
                shutil.rmtree(folder.rename(root / f"old-{folder.name}"))


def _all_contents(session: Session) -> Iterator[SourceContent]:
    space_ids = session.scalars(select(Space.id)).all()
    for contents in source_contents(session, space_ids).values():
        yield from contents.values()


def _root() -> Path:
    return get_settings().database_path.parent / "content"


#: The name of the folder for some collections. They are never changed, only
#: replaced by others, so the answer stays right.
_digests: dict[tuple[uuid.UUID, ...], str] = {}


def _digest(session: Session, collection_ids: tuple[uuid.UUID, ...]) -> str:
    """Return a hash of the names, paths and contents in some collections."""
    if collection_ids not in _digests:
        digest = hashlib.sha256()
        for listed in _listed(session, collection_ids):
            digest.update("\0".join((*listed, "")).encode())
        if len(_digests) >= 4096:
            _digests.clear()
        _digests[collection_ids] = digest.hexdigest()
    return _digests[collection_ids]


def _listed(
    session: Session, collection_ids: tuple[uuid.UUID, ...]
) -> Iterator[tuple[str, str, str]]:
    """Yield ``(repository, path, sha256)`` for all files."""
    for name, path, sha256 in session.execute(
        select(Collection.name, File.path, File.sha256)
        .join(File, File.collection_id == Collection.id)
        .where(Collection.id.in_(collection_ids))
        .order_by(Collection.name, Collection.id, File.path)
    ):
        yield name, path, sha256 or ""


def _unpack(session: Session, source_id: uuid.UUID, folder: Path) -> None:
    """
    Write the present files of a source into the new *folder*.

    They are other people's files. The library refuses paths that lead out of
    a repository (:func:`~purveyor.paths.checked_path`, asked once more here),
    nothing but plain files is written, and all of them into an empty folder,
    where no link can be in the way. Every transaction has the write lock of
    the database, so nobody else unpacks the same folder at the same time.
    """
    folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fresh = Path(tempfile.mkdtemp(prefix="new-", dir=folder.parent))
    try:
        numbers: dict[str, str] = {}
        for file in files(session, source_id):
            number = numbers.setdefault(file.collection, str(len(numbers)))
            checked_path(file.path)
            _write(fresh / number / file.path, file.content)
        # Otherwise a power cut could leave the folder with empty files.
        os.sync()
        fresh.rename(folder)
    except BaseException:
        shutil.rmtree(fresh, ignore_errors=True)
        raise


def _write(path: Path, content: bytes) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as file:
            file.write(content)
    except OSError as exc:
        if exc.errno not in _IMPOSSIBLE:
            raise


def _not_unpacked(
    session: Session, source_id: uuid.UUID, content: SourceContent
) -> Iterator[Problem]:
    """Yield a problem for each file :func:`_unpack` had to leave out."""
    collection_ids = tuple(
        session.scalars(
            select(Collection.id).where(
                Collection.source_id == source_id, Collection.job_id.is_(None)
            )
        )
    )
    for repository, path, _ in _listed(session, collection_ids):
        number = content.repositories.index(repository)
        with contextlib.suppress(OSError):
            if (content.folder / str(number) / path).is_file():
                continue
        yield content.located(
            Problem(
                code="file_name",
                message="this file cannot be stored under its name, so it is "
                "left out",
                subject=f"{number}/{path}",
            )
        )
