"""
Files that cannot be read never break a request.

Whoever may write into a repository can put anything there. The spaces that do
not have it notice nothing, those who read the space keep its other kits, and
its managers see what is wrong at the source.
"""

from __future__ import annotations

import asyncio
import tracemalloc
from pathlib import Path
from typing import Any

import pytest
from fastmcp import Client
from purveyor.sync.delivery import TooLargeError

from app.catalog_files import (
    MAX_FILE_BYTES,
    UnreadableFileError,
    parse_toml,
)
from app.main import mcp
from app.services.kit_service import list_kits
from app.visibility import visible_catalog
from tests.catalogs import Spaces, files_in, signed_in, write_kit

DEEP = b"x = " + b"[" * 3000
LONG_NUMBER = b"x = " + b"1" * 5000 + b"\n"
TOO_LARGE = b"# " + b"x" * MAX_FILE_BYTES + b"\nmandatory = []\n"
NO_UTF8 = b"\xff\xfe\xfa base"

RULES = {
    "deep rules": DEEP,
    "long number in rules": LONG_NUMBER,
    "too large rules": TOO_LARGE,
    "rules without UTF-8": NO_UTF8,
}
KIT_FILES = {
    "deep index": ("v1/instructions/index.toml", DEEP),
    "long number in index": ("v1/instructions/index.toml", LONG_NUMBER),
    "deep manifest": ("applicability.json", b"[" * 200_000),
    "nested manifest": (
        "applicability.json",
        b'{"x": ' + b"[" * 100 + b"]" * 100 + b"}",
    ),
    "section without UTF-8": ("v1/instructions/more.md", NO_UTF8),
    "core section without UTF-8": ("v1/instructions/rules.md", NO_UTF8),
}


def _files(spaces: Spaces) -> dict[str, bytes]:
    folder = spaces.folder("alpha")
    write_kit(folder, "good-kit", "prepare a base", ("v1", "v2"))
    write_kit(folder, "bad-kit", "prepare another base")
    return {
        path.relative_to(folder).as_posix(): path.read_bytes()
        for path in folder.rglob("*")
        if path.is_file()
    }


def _resolved(**arguments: Any) -> dict[str, Any]:
    async def call() -> Any:
        async with Client(mcp) as client:
            return await client.call_tool(
                "resolve_kits", {"task": "prepare a base", **arguments}
            )

    return dict(asyncio.run(call()).data)


@pytest.mark.parametrize("content", RULES.values(), ids=RULES)
def test_rules_that_cannot_be_read_count_as_empty(
    spaces: Spaces, content: bytes
) -> None:
    """Ensure the kits stay, and the source has one short problem."""
    files = _files(spaces)
    (problem,) = spaces.sync("alpha", files={**files, "catalog.toml": content})
    assert problem["subject"] == "catalog.toml"
    assert problem["message"].startswith("the file is ignored: it ")
    assert len(problem["message"]) < 400
    assert {kit["name"] for kit in _resolved()["kits"]} == {
        "good-kit",
        "bad-kit",
    }


@pytest.mark.parametrize(("file", "content"), KIT_FILES.values(), ids=KIT_FILES)
def test_a_kit_that_cannot_be_loaded(
    spaces: Spaces, file: str, content: bytes
) -> None:
    """Ensure it is listed with the reason, never offered, and hides neither
    the other kits of the space nor anything of another one."""
    write_kit(spaces.folder("beta"), "beta-kit", "prepare a beta base")
    spaces.sync("beta")
    files = {**_files(spaces), f"bad-kit/{file}": content}
    (problem,) = spaces.sync("alpha", files=files)
    assert problem["code"] == "broken_kit"
    assert problem["subject"].startswith("bad-kit")
    assert len(problem["message"]) < 400

    listed = {kit["name"]: kit["error"] for kit in list_kits()}
    assert listed == {
        "bad-kit": problem["message"],
        "beta-kit": None,
        "good-kit": None,
    }
    answer = _resolved()
    assert {kit["name"] for kit in answer["kits"]} == {"good-kit", "beta-kit"}
    assert [w["kit"] for w in answer["warnings"]] == ["bad-kit"]

    spaces.let("bob", "beta", "read")
    with signed_in("bob"):
        answer = _resolved()
    assert [kit["name"] for kit in answer["kits"]] == ["beta-kit"]
    assert answer["warnings"] == []


def test_a_pinned_major_that_cannot_be_loaded_is_left_out(
    spaces: Spaces,
) -> None:
    """Ensure one bad older major does not fail the answer with all the
    others, and the newer major stays in use."""
    files = _files(spaces)
    old = "good-kit/v1/instructions/more.md"
    (problem,) = spaces.sync("alpha", files={**files, old: NO_UTF8})
    assert problem["subject"] == "good-kit/v1"

    kits = {kit["name"]: kit["version"] for kit in _resolved()["kits"]}
    assert kits == {"good-kit": "v2", "bad-kit": "v1"}
    pinned = _resolved(pins={"good-kit": "v1"})
    assert [kit["name"] for kit in pinned["kits"]] == ["bad-kit"]


def test_the_parsed_files_of_a_source_have_a_common_limit(
    spaces: Spaces, tmp_path: Path
) -> None:
    """Ensure parsing ends at the limit, whatever the files are called: kits
    before it work, and none after it is served without what it asks for."""
    for name in ("a/first-kit", "n/late-kit"):
        folder, _, kit = name.partition("/")
        write_kit(tmp_path / folder, kit, "prepare a base")
        (tmp_path / name / "applicability.json").write_text(
            '{"requires_tools": ["mail.send"]}'
        )
    comment = b"#" * MAX_FILE_BYTES
    files = {
        **files_in(tmp_path),
        "b/catalog.toml": TOO_LARGE,  # not parsed, so it does not count
        **{f"m/{i:02}/scripts/catalog.toml": comment for i in range(15)},
        "m/x/eval-cases.yaml": comment,
        "z/catalog.toml": b'mandatory = ["late-kit"]',
    }
    problems = {
        problem["subject"]: problem["message"]
        for problem in spaces.sync("alpha", files=files)
    }
    assert problems.pop("b/catalog.toml") == (
        "the file is ignored: it is larger than 256 KB"
    )
    limit = "comes after the first 4 MB of TOML, JSON and YAML in the source"
    assert problems == {
        "m/x/eval-cases.yaml": f"the file is ignored: it {limit}",
        "n/late-kit/v1": f"Index for kit 'late-kit' {limit}",
        "z/catalog.toml": f"the file is ignored: it {limit}",
    }
    answer = _resolved()
    assert [kit["name"] for kit in answer["kits"]] == ["first-kit"]
    assert [w["kit"] for w in answer["warnings"]] == ["late-kit"]


def test_a_long_key_costs_nothing() -> None:
    """Ensure a small file cannot take all memory: the parser needs 260 MB for
    this one, and four times that for twice the length."""
    tracemalloc.start()
    try:
        with pytest.raises(UnreadableFileError, match="more than 100 dots"):
            parse_toml(".".join("a" * 8000) + " = 1")
        assert tracemalloc.get_traced_memory()[1] < 1024 * 1024
    finally:
        tracemalloc.stop()


def test_a_source_has_a_limit(spaces: Spaces) -> None:
    """Ensure no source fills the memory of the server: one with more than
    50 MB is refused before any of its files arrive."""
    part = bytes(13 * 1024 * 1024)
    files = {f"kit/v1/assets/{n}": part for n in range(4)}
    with pytest.raises(TooLargeError, match="allowed are 52428800"):
        spaces.sync(files=files)


def test_a_repaired_kit_comes_back(spaces: Spaces) -> None:
    """Ensure the check is repeated when the files change."""
    files = _files(spaces)
    section = "bad-kit/v1/instructions/more.md"
    for content, usable in ((NO_UTF8, False), (files[section], True)):
        spaces.sync("alpha", files={**files, section: content})
        kit = visible_catalog().find_kit("bad-kit")
        assert kit is not None
        assert (kit.kit.error() is None) is usable
