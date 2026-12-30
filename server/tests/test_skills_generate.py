"""Tests for rendering a kit major as skill files."""

import pytest
from fastmcp.skills import Skill

from app.skills.generate import (
    SKILL_FILE,
    SkillSection,
    SkillSource,
    file_uri,
    frontmatter_values,
    parse_file_uri,
    render_skill_files,
    skill_description,
)


def _source(**overrides: object) -> SkillSource:
    values: dict[str, object] = {
        "name": "module-demo",
        "version": "v2",
        "summary": "Demo kit for tests.",
        "requires_tools": [],
        "always_load_ids": ["invariant"],
        "always_load_markdown": "## Invariants\n\nKeep it small.\n",
        "sections": [
            SkillSection(
                id="testing",
                title="Testing",
                gloss="How to test it.",
                body="## Testing\n\nUse pytest.\n",
            ),
            SkillSection(id="extra", title="Extra", gloss="", body="X\n"),
        ],
    }
    values.update(overrides)
    return SkillSource(**values)  # type: ignore[arg-type]


def test_rendering_is_deterministic() -> None:
    """
    Ensure the same kit content always renders to the same bytes.
    """
    assert render_skill_files(_source()) == render_skill_files(_source())


def test_skill_md_layout() -> None:
    """
    Ensure SKILL.md holds frontmatter, always-load text, then section links.
    """
    text = render_skill_files(_source())[SKILL_FILE].decode()

    assert text == (
        "---\n"
        'name: "module-demo"\n'
        'description: "Demo kit for tests."\n'
        "metadata:\n"
        '  version: "v2"\n'
        "---\n"
        "\n"
        "## Invariants\n\nKeep it small.\n"
        "\n"
        "## More in this skill\n\n"
        "Read a file of this skill when the task reaches its topic:\n\n"
        "- [Testing](testing.md): How to test it.\n"
        "- [Extra](extra.md)\n"
    )


def test_only_on_demand_sections_get_their_own_file() -> None:
    """
    Ensure always-load sections live only in SKILL.md.
    """
    files = render_skill_files(_source())

    assert list(files) == [SKILL_FILE, "testing.md", "extra.md"]
    assert files["testing.md"] == b"## Testing\n\nUse pytest.\n"


def test_frontmatter_parses_to_the_declared_values() -> None:
    """
    Ensure the hand-written frontmatter is the YAML a skill parser reads.
    """
    source = _source(
        summary='Quotes "here" and ümlauts: ok',
        requires_tools=["mail.send", "crm/lookup"],
    )
    skill = Skill.from_files(render_skill_files(source))

    assert skill.frontmatter.root == {
        "name": "module-demo",
        "description": 'Quotes "here" and ümlauts: ok',
        "metadata": {"version": "v2", "requires-tools": "mail.send crm/lookup"},
    }


def test_frontmatter_data_matches_the_served_file() -> None:
    """
    Ensure the frontmatter data equals what SKILL.md parses to.
    """
    source = _source(requires_tools=["mail.send"])
    skill = Skill.from_files(render_skill_files(source))

    assert skill.frontmatter.root == frontmatter_values(source)


def test_kit_without_on_demand_sections_has_no_link_list() -> None:
    """
    Ensure a kit of only always-load sections renders a bare SKILL.md.
    """
    files = render_skill_files(_source(sections=[]))

    assert list(files) == [SKILL_FILE]
    assert "More in this skill" not in files[SKILL_FILE].decode()


def test_section_named_skill_collides() -> None:
    """
    Ensure a section that would overwrite SKILL.md is rejected.
    """
    clash = SkillSection(id="SKILL", title="S", gloss="", body="x\n")
    with pytest.raises(ValueError, match="collides"):
        render_skill_files(_source(sections=[clash]))


def test_description_is_cut_to_the_spec_limit() -> None:
    """
    Ensure a long kit summary fits the 1024-character description limit.
    """
    assert len(skill_description("word " * 400)) <= 1024


@pytest.mark.parametrize(
    "uri",
    [
        "skill://v2/module-demo/SKILL.md",
        "skill://v10/module-demo/testing.md",
        "skill://v2/module-demo/scripts/check.py",
        "skill://v2/crew/module-demo/assets/hook.json",
        "skill://v2/module-demo/scripts/SKILL.md",
    ],
)
def test_uri_round_trip(uri: str) -> None:
    """
    Ensure kit skill URIs parse back into the URI they came from.
    """
    parsed = parse_file_uri(uri)

    assert parsed is not None and file_uri(*parsed) == uri


@pytest.mark.parametrize(
    "uri",
    [
        "skill://module-demo/SKILL.md",
        "skill://v2/Module_Demo/SKILL.md",
        "skill://v2/crew/module-demo/sub/file.md",
        "skill://v2/crew/module-demo/scripts/../x.py",
        "skill://latest/module-demo/SKILL.md",
        "file://v2/module-demo/SKILL.md",
    ],
)
def test_foreign_uris_are_not_kit_skills(uri: str) -> None:
    """
    Ensure URIs that are not skill://v<N>/[<space>/]<kit>/<file> are
    rejected.
    """
    assert parse_file_uri(uri) is None
