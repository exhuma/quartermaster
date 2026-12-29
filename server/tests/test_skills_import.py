"""
Tests for importing an Agent Skills folder as a kit (``app.skills_import``).

Uses the sample skill in ``tests/fixtures/skills/release-notes``: a
``SKILL.md`` with frontmatter, a nested Markdown reference linked from the
body, a top-level Markdown template and a shell script.
"""

import json
import shutil
from pathlib import Path

import pytest

from app.kits import find_kit, read_kit, read_kit_outline
from app.skills.catalog import kit_skill
from app.skills_import import main, section_file_for
from app.visibility import VisibleKit, folder_catalog

_SAMPLE = Path(__file__).parent / "fixtures" / "skills" / "release-notes"


@pytest.fixture()
def kits_root(tmp_path: Path) -> Path:
    """An empty kit catalog."""
    return tmp_path / "kits"


def _kit(kits_root: Path) -> VisibleKit:
    return find_kit("release-notes", folder_catalog(kits_root))


def _import(kits_root: Path, *extra: str, source: Path = _SAMPLE) -> int:
    return main([str(source), "--kits-root", str(kits_root), *extra])


def test_import_creates_a_loadable_kit(kits_root: Path) -> None:
    """
    Ensure the imported kit's sections load in the expected order.
    """
    assert _import(kits_root) == 0

    outline = read_kit_outline(_kit(kits_root), "v1")
    assert [(s["id"], s["always_load"]) for s in outline["sections"]] == [
        ("skill", True),
        ("references-style-guide", False),
        ("template", False),
    ]


def test_import_writes_only_requires_tools(kits_root: Path) -> None:
    """
    Ensure applicability.json carries only the skill's requires_tools.
    """
    _import(kits_root)

    manifest = json.loads(
        (kits_root / "release-notes" / "applicability.json").read_text()
    )
    assert manifest == {"requires_tools": ["github.pulls", "mail.send"]}


def test_body_links_follow_renamed_files(kits_root: Path) -> None:
    """
    Ensure a link to a renamed Markdown file points at its section file.
    """
    _import(kits_root)

    body = read_kit(_kit(kits_root), "v1", sections=["skill"])
    assert "[style guide](references-style-guide.md)" in body


def test_imported_kit_round_trips_as_a_skill(kits_root: Path) -> None:
    """
    Ensure the imported kit is served back as a skill with the same text.
    """
    _import(kits_root)

    skill = kit_skill(folder_catalog(kits_root), "release-notes", "v1")
    assert skill is not None
    assert list(skill.content.entries) == [
        "SKILL.md",
        "references-style-guide.md",
        "template.md",
    ]
    assert (
        b"Group merged pull requests by theme."
        in skill.content.texts["SKILL.md"]
    )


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
        "index.toml summary: resolve_kits selects kits by their",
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
    assert list(_kit(kits_root).kit.majors) == ["v1", "v2"]


def test_folder_name_must_match_the_skill_name(
    kits_root: Path, tmp_path: Path
) -> None:
    """
    Ensure an invalid skill folder is rejected without writing anything.
    """
    misnamed = tmp_path / "other-name"
    shutil.copytree(_SAMPLE, misnamed)

    assert _import(kits_root, source=misnamed) == 1
    assert not kits_root.exists()


def test_quotes_in_the_text_survive(kits_root: Path, tmp_path: Path) -> None:
    """
    Ensure the written index.toml has a title and a summary as they were.
    """
    quoted = tmp_path / "release-notes"
    quoted.mkdir()
    (quoted / "SKILL.md").write_text(
        "---\nname: release-notes\n"
        'description: Say "hi" \\ ok\n---\n# He said "hi" \\ ok\n'
    )

    assert _import(kits_root, source=quoted) == 0
    outline = read_kit_outline(_kit(kits_root))
    assert outline["summary"] == 'Say "hi" \\ ok'
    assert outline["sections"][0]["title"] == 'He said "hi" \\ ok'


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
