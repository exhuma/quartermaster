"""
Tests for importing an Agent Skills folder as a kit (``app.skills_import``).

Uses the sample skill in ``tests/fixtures/skills/release-notes``: a
``SKILL.md`` with frontmatter, a nested Markdown reference linked from the
body, a top-level Markdown template and a shell script.
"""

import json
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import kits as kits_mod
from app.skills import catalog as skills_catalog
from app.skills_import import main, section_file_for

_SAMPLE = Path(__file__).parent / "fixtures" / "skills" / "release-notes"


@pytest.fixture()
def kits_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty kit catalog the kit read path is pointed at."""
    root = tmp_path / "kits"
    root.mkdir()
    settings = SimpleNamespace(
        kits_root=root, private_kits_root=tmp_path / "private"
    )
    monkeypatch.setattr("app.kits.get_settings", lambda: settings)
    monkeypatch.setattr("app.private_kits.get_settings", lambda: settings)
    skills_catalog.clear_cache()
    return root


def _import(kits_root: Path, *extra: str, source: Path = _SAMPLE) -> int:
    return main([str(source), "--kits-root", str(kits_root), *extra])


def test_import_creates_a_loadable_kit(kits_root: Path) -> None:
    """
    Ensure the imported kit's sections load in the expected order.
    """
    assert _import(kits_root) == 0

    outline = kits_mod.read_kit_outline("release-notes", "v1")
    assert [(s["id"], s["always_load"]) for s in outline["sections"]] == [
        ("skill", True),
        ("references-style-guide", False),
        ("template", False),
    ]


def test_import_writes_a_neutral_manifest(kits_root: Path) -> None:
    """
    Ensure applicability.json has no traits and carries requires_tools.
    """
    _import(kits_root)

    manifest = json.loads(
        (kits_root / "release-notes" / "applicability.json").read_text()
    )
    assert (manifest["domains"], manifest["requires_tools"]) == (
        [],
        ["github.pulls", "mail.send"],
    )


def test_body_links_follow_renamed_files(kits_root: Path) -> None:
    """
    Ensure a link to a renamed Markdown file points at its section file.
    """
    _import(kits_root)

    body = kits_mod.read_kit("release-notes", "v1", sections=["skill"])
    assert "[style guide](references-style-guide.md)" in body


def test_imported_kit_round_trips_as_a_skill(kits_root: Path) -> None:
    """
    Ensure the imported kit is served back as a skill with the same text.
    """
    _import(kits_root)

    skill = skills_catalog.kit_skill("release-notes", "v1", subject=None)
    assert skill is not None
    assert list(skill.files) == [
        "SKILL.md",
        "references-style-guide.md",
        "template.md",
    ]
    assert b"Group merged pull requests by theme." in skill.files["SKILL.md"]


def test_import_reports_what_needs_review(
    kits_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """
    Ensure skipped files, renames and dropped fields are reported.
    """
    _import(kits_root)

    out = capsys.readouterr().out
    for expected in (
        "not imported (not Markdown): scripts/collect.sh",
        "renamed references/Style-Guide.md -> references-style-guide.md",
        "frontmatter fields not carried over: license, metadata.author",
        "applicability.json: add domains",
    ):
        assert expected in out


def test_non_markdown_files_are_not_copied(kits_root: Path) -> None:
    """
    Ensure files that are not Markdown stay out of the catalog.
    """
    _import(kits_root)

    assert not list(kits_root.rglob("collect.sh"))


def test_importing_an_existing_major_fails(kits_root: Path) -> None:
    """
    Ensure an import never overwrites an existing kit major.
    """
    _import(kits_root)

    assert _import(kits_root) == 1


def test_import_adds_a_major_to_an_existing_kit(kits_root: Path) -> None:
    """
    Ensure --major adds a new major next to the existing ones.
    """
    _import(kits_root)

    assert _import(kits_root, "--major", "v2") == 0
    assert kits_mod._available_versions("release-notes") == ["v1", "v2"]


def test_folder_name_must_match_the_skill_name(
    kits_root: Path, tmp_path: Path
) -> None:
    """
    Ensure an invalid skill folder is rejected without writing anything.
    """
    misnamed = tmp_path / "other-name"
    shutil.copytree(_SAMPLE, misnamed)

    assert _import(kits_root, source=misnamed) == 1
    assert list(kits_root.iterdir()) == []


def test_files_mapping_to_one_section_are_rejected(
    kits_root: Path, tmp_path: Path
) -> None:
    """
    Ensure two Markdown files that flatten to one name are an error.
    """
    clash = tmp_path / "release-notes"
    shutil.copytree(_SAMPLE, clash)
    (clash / "references-style-guide.md").write_text("# Clash\n")

    assert _import(kits_root, source=clash) == 1


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("template.md", "template.md"),
        ("references/Style-Guide.md", "references-style-guide.md"),
        ("docs/API Reference.MD", "docs-api-reference.md"),
    ],
)
def test_section_file_names(path: str, expected: str) -> None:
    """
    Ensure skill file paths flatten into valid kit section file names.
    """
    assert section_file_for(path) == expected
