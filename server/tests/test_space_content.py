"""
Tests for the kits and prompts that the files of sources make up.
"""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any
from weakref import ref

import pytest
from purveyor.sources.models import Source
from purveyor.spaces.models import Space
from sqlalchemy import delete, select
from sqlalchemy.exc import OperationalError

from app.catalog.errors import KitChangedError
from app.catalog_totals import catalog_totals, each_space
from app.config import get_settings
from app.database import reading
from app.health import readyz
from app.kit_index import Kit
from app.kit_search import search_catalog
from app.kits import read_kit
from app.resolver import resolve_kits
from app.skills.catalog import KitSkill, kit_skill
from app.source_catalog import SourceCatalog
from app.spaces import content
from app.spaces.source_state import source_states
from app.visibility import visible_catalog
from tests.catalogs import (
    Repository,
    Spaces,
    files_in,
    signed_in,
    transaction,
    write_kit,
)

_SCRIPT = "scripts/check.py"


def _text(name: str = "tone") -> str:
    kit = visible_catalog().find_kit(name)
    assert kit is not None
    return read_kit(kit)


def _skill() -> KitSkill:
    skill = kit_skill(visible_catalog(), "tone", "v1")
    assert skill is not None
    return skill


def _script(kit: Path, text: bytes) -> Path:
    path = kit / "v1" / _SCRIPT
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(text)
    return path


def test_requests_see_one_version_while_syncs_end(spaces: Spaces) -> None:
    """Ensure no request ever gets a mixture of two versions, a part of one
    or nothing, while a source changes again and again."""
    versions = ["version one", "version two"]
    folder = spaces.folder()
    names = [f"kit-{i}" for i in range(20)]

    def publish(text: str) -> None:
        for name in names:
            write_kit(folder, name, text)
        assert spaces.sync() == []

    publish(versions[0])
    ended = threading.Event()
    seen: list[set[str]] = []

    def read() -> None:
        with signed_in():
            while not ended.is_set():
                catalog = visible_catalog()
                texts = "".join(read_kit(kit) for kit in catalog.kits)
                found = {v for v in versions if v in texts}
                seen.append(
                    found if len(catalog.kits) == len(names) else {"part"}
                )
                time.sleep(0.01)  # or the syncs get hardly any time

    readers = [threading.Thread(target=read, daemon=True) for _ in range(3)]
    for reader in readers:
        reader.start()
    for turn in range(1, 9):
        before = len(seen)
        publish(versions[turn % 2])
        late = time.monotonic() + 30
        while {versions[turn % 2]} not in seen[before:]:
            assert time.monotonic() < late, "nobody got the new version"
            time.sleep(0.01)
    ended.set()
    for reader in readers:
        reader.join()
    assert all(found in ({v} for v in versions) for found in seen)


def test_requests_go_on_while_something_is_written(spaces: Spaces) -> None:
    """Ensure whatever only reads neither waits for a transaction that writes
    nor sees any of it, and cannot write by mistake."""
    _script(write_kit(spaces.folder(), "tone", "hum"), b"x = 1")
    spaces.sync()
    answers: list[object] = []

    def ask() -> None:
        with signed_in():
            answers.append(
                (
                    _text().count("Always hum"),
                    _skill().read(_SCRIPT),
                    catalog_totals().kits,
                    resolve_kits(task="hum a tone")["kits"][0]["name"],
                    readyz().status_code,
                )
            )

    requests = [threading.Thread(target=ask, daemon=True) for _ in range(20)]
    with transaction() as session:
        session.execute(delete(Space))
        for request in requests:
            request.start()
        late = time.monotonic() + 8
        for request in requests:
            request.join(max(0, late - time.monotonic()))
        assert answers == [(1, b"x = 1", 1, "tone", 200)] * 20
    assert visible_catalog().kits == ()

    with (
        reading(get_settings().database_path) as session,
        pytest.raises(OperationalError, match="readonly"),
    ):
        session.execute(delete(Source))


def test_a_catalog_is_made_once_and_blocks_nobody_else(
    spaces: Spaces, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure two requests and a sync that need the same new catalog wait for
    the first of them, and a request without it does not."""
    write_kit(spaces.folder(), "tone", "hum")
    write_kit(spaces.folder("other"), "voice", "sing")
    spaces.sync()
    spaces.sync("other")
    spaces.let("bob", "other", "read")
    made: list[str] = []
    begun, syncing, go = (threading.Event() for _ in range(3))

    def make(files: Any) -> SourceCatalog:
        catalog = SourceCatalog(files)
        [name] = [kit.name for kit in catalog.kits]
        made.append(name)
        if name == "tone":
            begun.set()
            assert go.wait(10)
        return catalog

    def take_over(*arguments: Any) -> Any:
        syncing.set()
        return content.take_over(*arguments)

    def ask() -> None:
        with signed_in():
            assert "hum" in _text()

    def sync() -> None:
        # The same files, so the same catalog.
        spaces.sync("twin", files=files_in(spaces.folder()))

    monkeypatch.setattr(content, "SourceCatalog", make)
    monkeypatch.setattr("tests.catalogs.take_over", take_over)
    threads = [
        threading.Thread(target=work, daemon=True) for work in (ask, sync, ask)
    ]
    threads[0].start()
    assert begun.wait(10)
    for thread in threads[1:]:
        thread.start()
    assert syncing.wait(10)
    with signed_in("bob"):
        assert "sing" in _text("voice")
    assert any(thread.is_alive() for thread in threads)
    go.set()
    for thread in threads:
        thread.join(10)
        assert not thread.is_alive()
    assert sorted(made) == ["tone", "voice"]


def test_an_old_request_does_not_harm_new_ones(
    spaces: Spaces, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure a request that began before a sync gets the old version, and the
    new one stays in memory for the others."""
    write_kit(spaces.folder(), "tone", "hum")
    spaces.sync()
    with reading(get_settings().database_path) as old:
        crew = old.scalars(select(Space)).all()
        write_kit(spaces.folder(), "tone", "sing")
        spaces.sync()
        assert "sing" in _text()
        [kit] = content.catalogs(old, crew)["crew"].kits.values()
        assert "How to hum" in kit.index(kit.latest).summary

    def make(_files: Any) -> SourceCatalog:
        raise AssertionError("the new version was forgotten")

    monkeypatch.setattr(content, "SourceCatalog", make)
    assert "sing" in _text()


def test_a_failed_sync_changes_nothing(
    spaces: Spaces, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure the old version stays when a sync fails at its very end."""
    write_kit(spaces.folder(), "tone", "the old way")
    spaces.sync()
    write_kit(spaces.folder(), "tone", "the new way")

    def fail(*arguments: Any) -> None:
        content.take_over(*arguments)
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patched:
        patched.setattr("tests.catalogs.take_over", fail)
        with pytest.raises(OSError, match="No space"):
            spaces.sync()
    assert "the old way" in _text()
    spaces.sync()
    assert "the new way" in _text()


def test_only_the_database_is_on_disk(spaces: Spaces) -> None:
    """Ensure a kit is served without writing any of it into a file."""
    kit = write_kit(spaces.folder(), "tone", "hum")
    _script(kit, b"x = 1")
    before = set(spaces.folder().parents[2].rglob("*"))
    spaces.sync()
    assert "hum" in _text()
    assert _skill().read(_SCRIPT) == b"x = 1"

    database = get_settings().database_path
    written = set(spaces.folder().parents[2].rglob("*")) - before
    assert {p.name.removeprefix(database.name) for p in written} <= {
        "",
        "-wal",
        "-shm",
    }


def test_nothing_keeps_an_old_version(spaces: Spaces) -> None:
    """Ensure a version that no source has any more takes memory only while a
    request uses it, whoever asks for what next."""

    def used() -> ref[Kit]:
        """Use a kit in every way that remembers something about it."""
        list(each_space())
        catalog_totals()
        resolve_kits(task="hum a tone")
        _skill().read("SKILL.md")
        search_catalog("hum", visible_catalog())
        return ref(_skill().kit.kit)

    write_kit(spaces.folder(), "tone", "hum")
    spaces.sync()
    first = used()
    begun = visible_catalog().find_kit("tone")
    assert begun is not None
    write_kit(spaces.folder(), "tone", "sing")
    spaces.sync()
    second = used()
    assert "Always hum" in read_kit(begun)
    del begun
    assert first() is None

    # A space of others, and of nobody any more.
    write_kit(spaces.folder("other"), "tone", "shout")
    spaces.sync("other")
    assert second() is not None
    with transaction() as session:
        session.execute(delete(Space).where(Space.slug == "crew"))
    with signed_in("nobody"):
        visible_catalog()
        assert second() is None


def test_the_kept_catalogs_have_a_limit(
    spaces: Spaces, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure catalogs that are too large together, or alone, are served all
    the same, and only the last one stays in memory."""
    write_kit(spaces.folder("crew"), "tone", "hum")
    write_kit(spaces.folder("other"), "voice", "sing")
    spaces.sync("crew")
    spaces.sync("other")

    def alive() -> list[bool]:
        kits = [ref(kit.kit) for kit in visible_catalog().kits]
        assert "hum" in _text("tone") and "sing" in _text("voice")
        return [kit() is not None for kit in kits]

    assert alive() == [True, True]
    monkeypatch.setattr(content, "_KEPT_BYTES", 1)
    assert alive() == [False, True]


def test_a_script_is_the_listed_one_or_none(
    spaces: Spaces, tmp_path: Path
) -> None:
    """Ensure nobody gets the script of another version or repository with the
    text of a kit, and an unrelated change of the space does not matter."""
    write_kit(tmp_path, "tone")
    kit = files_in(_script(write_kit(tmp_path, "tone"), b"mine").parents[3])
    other = {**kit, f"tone/v1/{_SCRIPT}": b"theirs"}
    spaces.sync(repositories=[("b", kit), ("c", other)])
    begun = _skill()
    assert begun.read(_SCRIPT) == b"mine"

    spaces.sync(repositories=[("a", {}), ("b", kit), ("c", other)])
    assert begun.read(_SCRIPT) == b"mine"

    spaces.sync(repositories=[("c", other)])
    with pytest.raises(KitChangedError, match="Load the kit again"):
        begun.read(_SCRIPT)
    assert _skill().read(_SCRIPT) == b"theirs"


def test_a_source_shows_what_is_wrong_with_its_files(spaces: Spaces) -> None:
    """Ensure problems of the files come with their place in the repository,
    and those between two sources appear and go with either of them."""

    def problems() -> dict[str, set[tuple[str, str]]]:
        with transaction() as session:
            sources = session.scalars(select(Source)).all()
            states = source_states(session, sources)
            assert all(
                (states[s.id].last_status == "partial")
                == bool(states[s.id].problems)
                for s in sources
            )
            return {
                s.name: {
                    (p["code"], p["subject"]) for p in states[s.id].problems
                }
                for s in sources
            }

    broken = write_kit(spaces.folder() / "kits", "broken")
    (broken / "v1/instructions/index.toml").write_text("nonsense")
    (spaces.folder() / "catalog.toml").write_text('mandatory = ["tone"]')
    spaces.sync()
    alone = {
        ("broken_kit", "kits/broken/v1"),
        ("unknown_kit", "catalog.toml"),
    }
    assert problems() == {"kits": alone}

    write_kit(spaces.folder("crew", "more") / "x", "tone")
    write_kit(spaces.folder("crew", "more"), "broken")
    spaces.sync("crew", "more")
    assert problems() == {
        "kits": alone - {("unknown_kit", "catalog.toml")},
        "more": {("duplicate_kit", "broken")},
    }


def test_a_kit_needs_a_folder_with_its_name(spaces: Spaces) -> None:
    """Ensure a kit at the top of a repository is no kit, and the managers of
    the source are told what to do."""
    kit = files_in(write_kit(spaces.folder(), "tone"))
    for repositories, place in (
        ([("a", kit)], "v1"),
        ([("a", {}), ("b", kit)], "b: v1"),
    ):
        [problem] = spaces.sync(repositories=repositories)
        assert (problem["code"], problem["subject"]) == ("kit_name", place)
        assert "a folder with the name" in problem["message"]
        assert visible_catalog().kits == ()


def test_repositories_of_a_source_are_not_mixed_up(
    spaces: Spaces, tmp_path: Path
) -> None:
    """Ensure each problem names its own repository, and the first of two kits
    counts, however many repositories come before: without files, with the
    same name, and new ones."""

    def kit(repository: str, name: str = "tone") -> dict[str, bytes]:
        write_kit(tmp_path / repository, name, repository)
        return files_in(tmp_path / repository)

    broken = {"bad/v1/instructions/index.toml": b"nonsense"}
    repositories: list[Repository] = [
        ("a-empty", {}),
        ("b-empty", {}),
        ("c-kits", {**kit("c-kits"), **broken}),
        ("twin", broken),
        ("twin", broken),
        *((f"y-{n}", {}) for n in range(5)),
        ("z-late", kit("z-late")),
    ]
    expected = [
        ("broken_kit", "c-kits: bad/v1"),
        ("broken_kit", "twin: bad/v1"),
        ("broken_kit", "twin: bad/v1"),
    ]

    def check() -> None:
        found = spaces.sync(repositories=repositories)
        assert [(p["code"], p["subject"]) for p in found] == expected
        assert "Always c-kits" in _text()

    check()
    repositories.insert(0, ("0-empty", {}))
    check()
    repositories[1] = ("a-empty", kit("a-empty", "first"))
    check()
    assert "Always a-empty" in _text("first")
