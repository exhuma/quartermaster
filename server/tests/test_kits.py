"""
Tests for finding, reading and versioning the kits of a folder.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from app.config import get_settings
from app.kit_changes import compare_kit_versions
from app.kit_index import BrokenKitError, validate_manifest
from app.kits import (
    KitNotFoundError,
    KitSectionNotFoundError,
    KitVersionNotFoundError,
    find_kit,
    kit_info,
    read_kit,
    read_kit_outline,
    resolve_effective_version,
    usable_kits,
)
from app.visibility import VisibleKit, folder_catalog
from tests.catalogs import write_kit


@pytest.fixture(autouse=True)
def _fresh_settings() -> Iterator[None]:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture()
def root(tmp_path: Path) -> Path:
    """A folder with ``alpha`` (two majors) and ``beta`` (one)."""
    write_kit(tmp_path, "alpha", "plan", ("v1", "v2"))
    write_kit(tmp_path, "beta", "build")
    return tmp_path


def _kit(root: Path, name: str = "alpha") -> VisibleKit:
    return find_kit(name, folder_catalog(root))


# --- finding ----------------------------------------------------------------


def test_kits_lie_in_any_folder(tmp_path: Path) -> None:
    """Ensure a kit is found at any depth, its majors in numeric order, and a
    folder that is no major version does not make a kit."""
    write_kit(tmp_path / "team" / "kits", "deep", "dig", ("v10", "v9"))
    write_kit(tmp_path, "flat", "paint")
    write_kit(tmp_path, "draft", "guess", ("main",))
    kits = {kit.name: kit for kit in folder_catalog(tmp_path).kits}
    assert set(kits) == {"deep", "flat"}
    info = kit_info(kits["deep"])
    assert info.versions == ("v9", "v10")
    assert info.latest_version == "v10"
    assert info.description == "How to dig, v10."


def test_a_missing_kit_is_not_found(root: Path) -> None:
    """Ensure a name that no kit has is an error of its own."""
    with pytest.raises(KitNotFoundError):
        find_kit("gamma", folder_catalog(root))


@pytest.mark.parametrize(
    ("file", "content", "reason"),
    [
        ("v1/instructions/index.toml", "summary = ", "Index for kit 'beta'"),
        ("v1/instructions/rules.md", None, "rules.md"),
        ("applicability.json", "{ not json", "Manifest for kit 'beta'"),
    ],
)
def test_a_broken_kit_does_not_take_the_others_with_it(
    root: Path, file: str, content: str | None, reason: str
) -> None:
    """Ensure a kit that cannot be loaded is listed with the reason and never
    offered, while the others stay usable."""
    path = root / "beta" / file
    path.write_text(content) if content else path.unlink()
    catalog = folder_catalog(root)

    broken = kit_info(find_kit("beta", catalog))
    assert broken.error is not None and reason in broken.error
    assert broken.versions == ("v1",)

    kits, warnings = usable_kits(catalog)
    assert [kit.name for kit in kits] == ["alpha"]
    assert warnings == [{"kit": "beta", "error": broken.error}]


def test_a_broken_older_major_cannot_be_read(root: Path) -> None:
    """Ensure a major that is broken raises, while the newest one works."""
    (root / "alpha/v1/instructions/index.toml").write_text("")
    with pytest.raises(BrokenKitError):
        read_kit(_kit(root), "v1")
    assert "Always plan" in read_kit(_kit(root), "v2")


# --- reading ----------------------------------------------------------------


def test_read_kit_serves_whole_kits_and_single_sections(root: Path) -> None:
    """Ensure sections come in document order whatever order is asked, and
    the newest major is the default."""
    folder = root / "alpha"
    (folder / "v1/instructions/rules.md").write_text("## Rules\n\nOld.\n")
    kit = _kit(root)
    rules, more = "## Rules\n\nAlways plan.", "## More\n\nSometimes plan."
    assert read_kit(kit) == f"{rules}\n\n{more}\n"
    assert read_kit(kit, sections=["more", "rules"]) == read_kit(kit)
    assert read_kit(kit, sections=["more"]) == f"{more}\n"
    assert "Old." in read_kit(kit, "v1")


def test_read_kit_names_what_is_missing(root: Path) -> None:
    """Ensure an unknown major and an unknown section are told apart, and
    the latter names the valid ones."""
    with pytest.raises(KitVersionNotFoundError):
        read_kit(_kit(root), "v99")
    with pytest.raises(KitSectionNotFoundError) as failed:
        read_kit(_kit(root), sections=["rules", "nope"])
    assert failed.value.unknown == ["nope"]
    assert failed.value.valid == ["rules", "more"]


def test_outline_lists_sections_without_their_text(root: Path) -> None:
    """Ensure the outline has all an agent needs to choose sections."""
    outline = read_kit_outline(_kit(root))
    assert outline["name"] == "alpha"
    assert outline["version"] == "v2"
    assert outline["summary"] == "How to plan, v2."
    assert outline["sections"] == [
        {
            "id": "rules",
            "title": "Rules: plan",
            "gloss": "When you plan.",
            "always_load": True,
            "bytes": len("## Rules\n\nAlways plan.\n"),
        },
        {
            "id": "more",
            "title": "More: plan",
            "gloss": "Before you plan.",
            "always_load": False,
            "bytes": len("## More\n\nSometimes plan.\n"),
        },
    ]


# --- comparing majors -------------------------------------------------------

_CHANGELOG = """# Changelog

## v2.0.0 — Major refactor

- Replaced the authentication flow.

## v1.10.0 — Feature

- Renamed several API routes.

## v1.2.0 — Docs

- Improved therapist scheduling wording (userXfacing).

## v1.0.0 — Initial release

- First release.
"""


@pytest.mark.parametrize(
    ("start", "end", "versions", "user_facing"),
    [
        ("v1.0.0", "v2.0.0", ["v1.2.0", "v1.10.0", "v2.0.0"], True),
        ("v1.2.0", "v1.10.0", ["v1.10.0"], True),
        # Words that only contain a keyword do not count.
        ("v1", "v1.2.0", ["v1.0.0", "v1.2.0"], False),
    ],
)
def test_compare_kit_versions(
    root: Path, start: str, end: str, versions: list[str], user_facing: bool
) -> None:
    """Ensure the changes after *start* up to *end* come oldest first, with a
    warning when users will notice them."""
    (root / "alpha" / "CHANGELOG.md").write_text(_CHANGELOG)
    result = compare_kit_versions(_kit(root), start, end)
    assert [c["version"] for c in result["changes"]] == versions
    assert result["user_facing_warning"] is user_facing


def test_compare_needs_a_changelog(root: Path) -> None:
    """Ensure a kit without a changelog is told apart from one without
    changes."""
    (root / "alpha" / "CHANGELOG.md").unlink()
    with pytest.raises(FileNotFoundError):
        compare_kit_versions(_kit(root), "v1", "v2")


# --- applicability.json -----------------------------------------------------


def test_manifest_keeps_tools_and_names_ignored_keys() -> None:
    """Ensure tool ids keep order and case, the longest one is accepted, and
    keys without an effect are only named."""
    tools = ["Mail.send", "srv-1/read_file", "ns:cap", "a" * 200]
    manifest = validate_manifest(
        {"requires_tools": tools, "priority": 70, "always_select": True}, "x"
    )
    assert manifest.requires_tools == tools
    assert manifest.ignored_keys == ("always_select", "priority")
    assert validate_manifest({}, "x").requires_tools == []


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("mail.send", "list of strings"),
        ([1], "list of strings"),
        ([""], "empty entry"),
        ([" mail.send"], "surrounding whitespace"),
        (["mail.send "], "surrounding whitespace"),
        (["mail send"], "invalid entry"),
        (["mail@send"], "invalid entry"),
        (["a" * 201], "longer than 200"),
        (["mail.send", "mail.send"], "more than once"),
    ],
)
def test_validate_manifest_rejects_bad_requires_tools(
    value: object, message: str
) -> None:
    """Ensure malformed tool ids are refused with the kit and the field."""
    with pytest.raises(ValueError, match=message) as excinfo:
        validate_manifest({"requires_tools": value}, "kit-x")
    assert "kit-x" in str(excinfo.value)
    assert "requires_tools" in str(excinfo.value)


@pytest.mark.parametrize(
    ("known", "warned"),
    [("mail.send\n", True), ("mail.send\nfiles/read\n", False), (None, False)],
)
def test_unknown_required_tools_warn_but_keep_the_kit(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    known: str | None,
    warned: bool,
) -> None:
    """Ensure only tools missing from the operator's list are warned about."""
    (root / "alpha" / "applicability.json").write_text(
        json.dumps({"requires_tools": ["mail.send", "files/read"]})
    )
    if known is not None:
        (root / "tools.txt").write_text(known)
        monkeypatch.setenv("QM_KNOWN_TOOLS_FILE", str(root / "tools.txt"))

    kits, warnings = usable_kits(folder_catalog(root))

    assert [kit.name for kit in kits] == ["alpha", "beta"]
    assert [w["kit"] for w in warnings] == (["alpha"] if warned else [])
    assert all(
        "files/read" in w["error"] and "mail.send" not in w["error"]
        for w in warnings
    )


# --- which version is served ------------------------------------------------


def test_effective_version(root: Path) -> None:
    """Ensure an explicit version beats a pin, a pin beats the newest major,
    and a kit below its newest major gets a note."""
    kit = _kit(root)
    note = "v1 is not the newest; v2 is available."
    assert resolve_effective_version(kit) == ("v2", None, False)
    assert resolve_effective_version(kit, pin="v2") == ("v2", None, True)
    assert resolve_effective_version(kit, pin="v1") == ("v1", note, True)
    assert resolve_effective_version(kit, version="v1", pin="v2") == (
        "v1",
        None,
        False,
    )
    with pytest.raises(KitVersionNotFoundError):
        resolve_effective_version(kit, version="v9")


def test_a_stale_pin_is_named_and_falls_back(root: Path) -> None:
    """Ensure a pin to a removed major never fails a request."""
    served, note, pinned = resolve_effective_version(_kit(root), pin="v9")
    assert (served, pinned) == ("v2", False)
    assert note == "The pinned v9 is not available; v2 is used instead."


# --- a real catalog ---------------------------------------------------------


@pytest.mark.skipif(
    "QM_TEST_CATALOG" not in os.environ,
    reason="QM_TEST_CATALOG names no folder with a real kit catalog",
)
def test_a_real_catalog_loads() -> None:
    """Ensure every major of a real catalog can be served."""
    catalog = folder_catalog(Path(os.environ["QM_TEST_CATALOG"]))
    assert catalog.kits
    assert usable_kits(catalog)[1] == []
    for kit in catalog.kits:
        for version in kit.kit.majors:
            assert read_kit_outline(kit, version)["sections"]
            assert read_kit(kit, version)
