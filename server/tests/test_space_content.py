"""
Tests for the folders the files of sources are unpacked into.
"""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest
from purveyor.errors import InvalidError
from purveyor.sources.models import Source
from purveyor.sync.models import File
from sqlalchemy import select, update

from app.config import get_settings
from app.kits import read_kit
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
    write_prompt,
)


def _folders() -> set[str]:
    """Return the names of the unpacked folders."""
    root = get_settings().database_path.parent / "content"
    return {p.name for p in root.iterdir() if not p.name.endswith(".unused")}


def _text(name: str = "tone") -> str:
    kit = visible_catalog().find_kit(name)
    assert kit is not None
    return read_kit(kit)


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


def test_a_failed_sync_changes_nothing(
    spaces: Spaces, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure the old version stays when the new one cannot be unpacked, and
    half a folder does not stay behind."""
    write_kit(spaces.folder(), "tone", "the old way")
    spaces.sync()
    before = _folders()
    write_kit(spaces.folder(), "tone", "the new way")

    def full(*_args: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "sync", full)
    with pytest.raises(OSError, match="No space"):
        spaces.sync()
    assert "the old way" in _text()
    assert _folders() == before


def test_a_missing_folder_is_unpacked_again(spaces: Spaces) -> None:
    """Ensure a new container or a deleted folder changes no answer."""
    write_kit(spaces.folder(), "tone", "hum")
    spaces.sync()
    (folder,) = _folders()
    root = get_settings().database_path.parent / "content"
    os.rename(root / folder, root.parent / "elsewhere")
    content._space_catalog.cache_clear()

    assert "hum" in _text()
    assert _folders() == {folder}


def test_old_folders_go_after_a_while(
    spaces: Spaces, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure a request can end with the version it began with, the folder of
    that version goes later, one in use never, and one that comes back into
    use counts from anew."""

    def prune() -> None:
        with transaction() as session:
            content.prune(session)

    write_kit(spaces.folder(), "tone", "one")
    spaces.sync()
    begun = visible_catalog().find_kit("tone")
    assert begun is not None
    (old,) = _folders()
    write_kit(spaces.folder(), "tone", "two")
    spaces.sync()
    prune()
    prune()
    assert "Always one" in read_kit(begun)

    later = time.time() + content._KEPT_SECONDS + 1
    monkeypatch.setattr(time, "time", lambda: later)
    write_kit(spaces.folder(), "tone", "one")
    spaces.sync()
    prune()
    assert old in _folders()

    write_kit(spaces.folder(), "tone", "three")
    spaces.sync()
    prune()
    assert "Always three" in _text()
    assert old in _folders()  # out of use again just now
    monkeypatch.setattr(time, "time", lambda: later + 3 * 3600)
    prune()
    assert old not in _folders()
    assert "Always three" in _text()


def test_strange_names_stay_inside_and_are_reported(
    spaces: Spaces, tmp_path: Path
) -> None:
    """Ensure files whose names cannot all exist together are left out and
    named, the other ones are served, and nothing lands anywhere else."""
    write_kit(spaces.folder(), "tone", "hum")
    files = files_in(spaces.folder())
    strange = {
        "prompts/a.md": b"# A\n\nText.\n",
        "prompts/a.md/v1/instructions/x.md": b"inside a file",
        f"{'x' * 300}/catalog.toml": b"",
        "kits/-rf/v1/instructions/index.toml": b"",
        "kits/‮evil/catalog.toml": b"",
        "0/catalog.toml": b"",
        "new-x/catalog.toml": b"",
    }
    before = {p for p in tmp_path.rglob("*") if "content" not in p.parts}
    problems = spaces.sync(files={**files, **strange})
    after = {p for p in tmp_path.rglob("*") if "content" not in p.parts}

    assert after == before
    assert "hum" in _text()
    assert [p.address for p in visible_catalog().prompts] == ["a"]
    left_out = {p["subject"][:20] for p in problems if p["code"] == "file_name"}
    assert left_out == {"prompts/a.md/v1/inst", "x" * 20}


@pytest.mark.parametrize(
    "path", ["../../evil.md", "/tmp/evil.md", "a/../../b", "a\nb"]
)
def test_no_path_leads_out_of_the_folder(spaces: Spaces, path: str) -> None:
    """Ensure a path that leads elsewhere is refused by the delivery, and once
    more when it is written, in case it got into the database."""
    with pytest.raises(InvalidError):
        spaces.sync(files={path: b"evil"})

    write_prompt(spaces.folder(), "a")
    spaces.sync()
    with transaction() as session:
        session.execute(update(File).values(path=path))
    content._digests.clear()
    before = {p for p in spaces.folder().parents[2].rglob("*")}
    with pytest.raises(InvalidError):
        visible_catalog()
    assert {p for p in spaces.folder().parents[2].rglob("*")} == before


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
