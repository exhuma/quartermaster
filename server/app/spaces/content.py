"""
The kits and prompts of spaces, made from the files of their sources.

The files are in the database. Which state of a source counts is not written
down anywhere: it follows from the files the database holds. So a sync replaces
all of them at once, for every worker process, when its transaction ends, and a
failed one replaces nothing. A request finds out what the caller may read, and
gets all text of it, in one transaction. A deleted source or a lost permission
counts from the next one on.

Making the catalog of a source reads all its text, so each worker process keeps
the catalogs it needed, by a hash of the files (:data:`_kept`). It never keeps
one that no source has any more. A request that still uses such a catalog keeps
it alive by itself.

Scripts and other files of kits are not in a catalog, which has their hashes
only. :func:`read_kit_file` gets one when somebody asks for it.

Requests read at the same time, and beside a transaction that writes
(:func:`app.database.reading`). One of them can still be in an older state of
the database than others, so none decides by its own state what is forgotten
(:func:`_forget_replaced`).

There are two kinds of locks. ``_lock`` guards what this module remembers. A
lock for each catalog lets the first thread make it while others that need the
same one wait for it, and nobody else does. They cannot block each other or the
database: who waits for one of them may have the write lock already
(:func:`take_over`), but who holds one never waits for the write lock. A thread
that reads does not need it, and one that writes got it with its first query,
before it came here. Nobody holds the locks of two catalogs, and nobody waits
for one while holding ``_lock``.
"""

from __future__ import annotations

import hashlib
import threading
import uuid
from collections import OrderedDict, defaultdict
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from weakref import WeakValueDictionary

from purveyor.identity import Principal
from purveyor.sources.models import Source
from purveyor.spaces.models import Space
from purveyor.spaces.service import SpaceService
from purveyor.sync.content import StoredFile, files
from purveyor.sync.delivery import Problem
from purveyor.sync.models import Collection, File
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.catalog.errors import KitChangedError
from app.catalog_files import read_bytes
from app.config import get_settings
from app.database import reading
from app.kit_files import KitFile
from app.source_catalog import SourceCatalog, SpaceCatalog
from app.spaces import POLICY, READ

#: How much text the kept catalogs may have together. It is far more than
#: hundreds of kits have, and little enough for a small server. The catalog
#: that was needed last stays even if it is larger.
_KEPT_BYTES = 256 * 1024 * 1024

#: Hold it to use one of the following. :func:`_forget_replaced` takes it
#: again when it finds out the hashes.
_lock = threading.RLock()

#: The catalogs to use again, the one that was needed last at the end.
_kept: OrderedDict[str, SourceCatalog] = OrderedDict()

#: The hash of the files of some collections. They are never changed, only
#: replaced by others, so the answer stays right.
_digests: dict[tuple[uuid.UUID, ...], str] = {}

#: Whoever makes the catalog with this hash holds its lock.
_making: WeakValueDictionary[str, threading.Lock] = WeakValueDictionary()

#: The kept catalogs, and those that only a request uses. The lock of a catalog
#: is the one to hold here.
_alive: WeakValueDictionary[str, SourceCatalog] = WeakValueDictionary()


@dataclass(frozen=True)
class SourceContent:
    """
    The present files of a source.

    :param id: The source.
    :param digest: A hash of all their paths and contents.
    :param collections: The names of the repositories by collection. Some can
        be without files.
    """

    id: uuid.UUID
    digest: str
    collections: Mapping[uuid.UUID, str]

    def located(self, problem: Problem) -> Problem:
        """Return *problem* with the path of its file in the repository, for
        those who don't know our numbers (:func:`_listed`)."""
        number, _, path = problem.subject.partition("//")
        if not number:
            return problem
        if len(self.collections) > 1:
            path = f"{list(self.collections.values())[int(number)]}: {path}"
        return Problem(code=problem.code, message=problem.message, subject=path)


def readable_spaces(session: Session, principal: Principal) -> list[Space]:
    """
    Return the spaces whose content *principal* may read, by address.
    """
    visible = SpaceService(session, POLICY).visible(principal)
    return [space for space, permissions in visible if READ in permissions]


def catalogs(
    session: Session, spaces: Sequence[Space]
) -> dict[str, SpaceCatalog]:
    """
    Return everything that some spaces hold, by address.

    What of it somebody may see is decided in :mod:`app.visibility` only.
    """
    contents = source_contents(session)
    _forget_replaced(contents)
    found = {
        space.slug: SpaceCatalog(
            [_catalog(session, content) for content in contents[space.id]]
        )
        for space in spaces
    }
    _limit_kept()
    return found


def catalog_states(session: Session) -> dict[str, tuple[str, ...]]:
    """
    Return what the catalog of each space is made of, by address: one that
    has the same state again is the same.
    """
    contents = source_contents(session)
    return {
        space.slug: tuple(content.digest for content in contents[space.id])
        for space in session.scalars(select(Space).order_by(Space.slug))
    }


def source_contents(
    session: Session,
) -> Mapping[uuid.UUID, list[SourceContent]]:
    """
    Return the present files of all sources by space, the first source first.

    A source without a successful sync is left out, and a space without
    sources has an empty list.
    """
    rows = session.execute(
        select(Source.space_id, Source.id, Collection.id, Collection.name)
        .join(Collection, Collection.source_id == Source.id)
        .where(Collection.job_id.is_(None))
        .order_by(Source.position, Source.id, Collection.name, Collection.id)
    )
    sources: dict[tuple[uuid.UUID, uuid.UUID], dict[uuid.UUID, str]] = {}
    for space_id, source_id, collection_id, name in rows:
        sources.setdefault((space_id, source_id), {})[collection_id] = name
    found: dict[uuid.UUID, list[SourceContent]] = defaultdict(list)
    for (space_id, source_id), collections in sources.items():
        digest = _digest(session, tuple(collections))
        found[space_id].append(SourceContent(source_id, digest, collections))
    return found


def _forget_replaced(
    contents: Mapping[uuid.UUID, Sequence[SourceContent]],
) -> None:
    """
    Forget the catalogs of files that no source has any more.

    :param contents: What the caller sees. If there is less than what is kept,
        the newest state decides: the caller may see an older one, or the
        changes of its own transaction.
    """
    seen = {c.digest for sources in contents.values() for c in sources}
    with _lock:
        if _kept.keys() <= seen:
            return
        # Opened with the lock, it has all that others can have kept.
        with reading(get_settings().database_path) as session:
            newest = [
                c
                for sources in source_contents(session).values()
                for c in sources
            ]
        for old in _digests.keys() - {tuple(c.collections) for c in newest}:
            del _digests[old]
        for gone in _kept.keys() - {c.digest for c in newest}:
            del _kept[gone]


def _catalog(session: Session, content: SourceContent) -> SourceCatalog:
    """Return the catalog of a source, and keep it for the next request."""
    catalog = _made(session, content)
    with _lock:
        _kept[content.digest] = catalog
        _kept.move_to_end(content.digest)
    return catalog


def _limit_kept() -> None:
    """Forget the catalogs that were not needed for the longest time, if all
    of them are too large together."""
    with _lock:
        size = sum(catalog.size for catalog in _kept.values())
        while size > _KEPT_BYTES and len(_kept) > 1:
            size -= _kept.popitem(last=False)[1].size


def _made(session: Session, content: SourceContent) -> SourceCatalog:
    """Return the catalog of a source, made anew if there is none."""
    with _lock:
        making = _making.setdefault(content.digest, threading.Lock())
    with making:
        catalog = _alive.get(content.digest)
        if catalog is None:
            catalog = SourceCatalog(_numbered(session, content))
            _alive[content.digest] = catalog
        return catalog


def take_over(session: Session, source: Source) -> list[Problem]:
    """
    Say what is wrong with the files a sync brought.

    It runs in the transaction of the sync, which makes them the present ones.
    The catalog is not kept: :mod:`app.spaces.upkeep` does that afterwards, and
    the transaction may still fail.

    :param session: The session of the sync.
    :param source: The source.
    :returns: The problems of the files themselves. What depends on the other
        sources of the space is found out by :func:`shared_problems`.
    """
    return [
        content.located(problem)
        for content in source_contents(session)[source.space_id]
        if content.id == source.id
        for problem in _made(session, content).problems
    ]


def shared_problems(
    session: Session, space_id: uuid.UUID
) -> dict[uuid.UUID, list[Problem]]:
    """
    Return the problems the sources of a space have with each other.

    They are found out when they are asked for: a sync of one source can
    cause or solve those of another.
    """
    present = source_contents(session)
    _forget_replaced(present)
    contents = present[space_id]
    catalog = SpaceCatalog([_catalog(session, c) for c in contents])
    _limit_kept()
    return {
        content.id: [content.located(problem) for problem in problems]
        for content, problems in zip(contents, catalog.problems, strict=True)
    }


def read_kit_file(space: str, file: KitFile) -> bytes:
    """
    Return the content of a script or other file of a kit.

    Whether the caller may see the kit is decided before, where the kit comes
    from (:mod:`app.visibility`).

    :param space: The address of the space of the kit.
    :param file: The file, as the kit lists it.
    :raises KitChangedError: If the space does not have this content under
        this path any more.
    """
    path = file.path.partition("//")[2]
    with reading(get_settings().database_path) as session:
        for source_id in session.scalars(
            select(Source.id).join(Space).where(Space.slug == space)
        ).all():
            for stored in files(session, source_id):
                if (stored.path, stored.sha256) == (path, file.sha256):
                    return read_bytes(stored)
    raise KitChangedError(path)


def _digest(session: Session, collection_ids: tuple[uuid.UUID, ...]) -> str:
    with _lock:
        known = _digests.get(collection_ids)
    if known is not None:
        return known
    digest = hashlib.sha256()
    for path, sha256 in _listed(session, collection_ids):
        digest.update(f"{path}\0{sha256}\0".encode())
    with _lock:
        _digests[collection_ids] = digest.hexdigest()
    return digest.hexdigest()


def _listed(
    session: Session, collection_ids: Sequence[uuid.UUID]
) -> Iterator[tuple[str, str | None]]:
    """
    Yield ``(path, sha256)`` for all files of a source, in the order of
    :func:`~purveyor.sync.content.files`.

    Several repositories of a source can have the same path, so ours begins
    with the number of the repository. The numbers have leading zeros, because
    kits are ordered by path. After them comes a folder without a name, so that
    nobody takes the number for that of a kit.
    """
    numbers = {id_: f"{i:06}" for i, id_ in enumerate(collection_ids)}
    for collection_id, path, sha256 in session.execute(
        select(Collection.id, File.path, File.sha256)
        .join(File, File.collection_id == Collection.id)
        .where(Collection.id.in_(collection_ids))
        .order_by(Collection.name, Collection.id, File.path)
    ):
        yield f"{numbers[collection_id]}//{path}", sha256


def _numbered(session: Session, content: SourceContent) -> Iterator[StoredFile]:
    """Yield the present files of a source with the paths of
    :func:`_listed`."""
    listed = _listed(session, tuple(content.collections))
    stored = files(session, content.id)
    for (path, _), file in zip(listed, stored, strict=True):
        yield replace(file, path=path)
