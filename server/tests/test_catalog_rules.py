"""
Tests for reading the rules file of a repository (``app.catalog_rules``).
"""

from datetime import date
from pathlib import Path

import pytest

from app.catalog_rules import CatalogRules, read_rules

_FILE = """
mandatory = ["tone", "a11y", "tone"]
[offer]
ux = 2026-12-23
[domains.web]
description = " Websites. "
"""


def _read(path: Path, text: str) -> tuple[CatalogRules, list[str]]:
    file = path / "catalog.toml"
    file.write_text(text)
    return read_rules(file)


def test_read_rules_parses_every_part(tmp_path: Path) -> None:
    """Ensure every part is read as written, and other keys are named."""
    rules, problems = _read(tmp_path, _FILE)
    assert problems == []
    assert rules.mandatory == ("tone", "a11y")
    assert dict(rules.offer) == {"ux": date(2026, 12, 23)}
    assert dict(rules.domains) == {"web": "Websites."}

    same, problems = _read(tmp_path, f"{_FILE}[subscribe]\na = 'v1'\n")
    assert same == rules
    assert problems == ["unknown keys are ignored: subscribe"]


@pytest.mark.parametrize(
    ("text", "part"),
    [
        ('mandatory = ["Bad Name"]', "mandatory"),
        ('mandatory = ["space/tone"]', "mandatory"),
        ('mandatory = "tone"', "mandatory"),
        ('[offer]\nux = "all"', "offer"),
        ("[offer]\nux = 2026-12-23T10:00:00", "offer"),
        ("[offer]\nUX = 2026-12-23", "offer"),
        ("[domains.Bad]\ndescription = 'x'", "domains"),
        ("[domains.web]\ndescription = ' '", "domains"),
    ],
)
def test_malformed_parts_are_empty_and_named(
    tmp_path: Path, text: str, part: str
) -> None:
    """Ensure a malformed part reads as empty with a problem naming it, while
    the other parts survive."""
    other = (
        'mandatory = ["tone"]\n' + text
        if part == "domains"
        else f'{text}\n[domains.ok]\ndescription = "Fine."\n'
    )
    rules, problems = _read(tmp_path, other)
    assert len(problems) == 1
    assert problems[0].startswith(f"'{part}' is ignored: ")
    assert not getattr(rules, part)
    assert bool(rules.mandatory) == (part == "domains")


def test_a_file_that_is_no_toml_has_no_rules(tmp_path: Path) -> None:
    """Ensure it never raises."""
    rules, problems = _read(tmp_path, "mandatory = [")
    assert rules == CatalogRules()
    assert len(problems) == 1 and problems[0].startswith("the file is ignored")
