"""
Tests for the rules file of a kit layer (``app.catalog_rules``): reading
it without ever raising, changing it without losing what it holds, and
the mandatory kits of company-wide layers that selection honours.
"""

import threading
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.catalog_rules import (
    CatalogRules,
    add_mandatory,
    company_mandatory,
    read_rules,
    remove_mandatory,
    set_offer,
    set_subscription,
    update_rules,
)
from app.config import KitLayerConfig
from app.retrieval_documents import build_documents

DAY = date(2026, 12, 23)


def _read(root: Path, company_wide: bool = False):
    return read_rules(root, layer="design", company_wide=company_wide)


def test_read_rules_parses_every_part(tmp_path: Path) -> None:
    """Ensure every part is read as written."""
    (tmp_path / "catalog.toml").write_text(
        'mandatory = ["tone", "programming/a11y", "tone"]\n'
        '[offer]\nux = 2026-12-23\n[subscribe]\n"events/plan" = "v2"\n'
        '[domains.web]\ndescription = " Websites. "\n'
    )
    rules, problems = _read(tmp_path)
    assert problems == []
    assert rules.mandatory == ("tone", "programming/a11y")
    assert dict(rules.offer) == {"ux": DAY}
    assert dict(rules.subscribe) == {"events/plan": "v2"}
    assert dict(rules.domains) == {"web": "Websites."}


@pytest.mark.parametrize(
    ("text", "part"),
    [
        ('mandatory = ["Bad Name"]', "mandatory"),
        ('mandatory = "tone"', "mandatory"),
        ('[offer]\nux = "all"', "offer"),
        ("[offer]\nux = 2026-12-23T10:00:00", "offer"),
        ("[offer]\nUX = 2026-12-23", "offer"),
        ('[subscribe]\nplan = "v1"', "subscribe"),
        ('[subscribe]\n"events/plan" = "latest"', "subscribe"),
        ('[subscribe]\n"events/plan" = 1', "subscribe"),
        ("[domains.Bad]\ndescription = 'x'", "domains"),
    ],
)
def test_malformed_parts_are_empty_and_named(
    tmp_path: Path, text: str, part: str
) -> None:
    """
    Ensure a malformed part reads as empty (nothing offered) with a problem
    naming the layer, while the other parts survive.
    """
    (tmp_path / "catalog.toml").write_text(
        f'{text}\n[domains.ok]\ndescription = "Fine."\n'
        if part != "domains"
        else f'mandatory = ["tone"]\n{text}\n'
    )
    rules, problems = _read(tmp_path)
    assert len(problems) == 1
    assert problems[0].startswith(
        f"catalog.toml of layer 'design' ignores '{part}'"
    )
    assert not getattr(rules, part)
    assert bool(rules.mandatory) == (part == "domains")


def test_unreadable_file_and_company_wide_tables(tmp_path: Path) -> None:
    """
    Ensure invalid TOML empties everything and a company-wide layer's
    offers and subscriptions are ignored, each with a problem.
    """
    path = tmp_path / "catalog.toml"
    path.write_text("mandatory = [")
    rules, problems = _read(tmp_path)
    assert rules == CatalogRules()
    assert "is ignored" in problems[0]

    path.write_text(
        'mandatory = ["tone"]\n[offer]\nux = 2026-12-23\n'
        '[subscribe]\n"events/plan" = "v1"\n'
    )
    rules, problems = _read(tmp_path, company_wide=True)
    assert rules == CatalogRules(mandatory=("tone",))
    assert ["for teams only" in p for p in problems] == [True, True]


def test_update_keeps_what_it_does_not_touch(tmp_path: Path) -> None:
    """
    Ensure a change rewrites what it is about only: domains and unknown
    keys stay, and a malformed file is refused untouched.
    """
    path = tmp_path / "catalog.toml"
    path.write_text(
        'mandatory = ["a"]\nextra = 1\n[domains.web]\ndescription = "Web."\n'
    )

    update_rules(tmp_path, lambda r: add_mandatory(r, "team/b"))
    update_rules(tmp_path, lambda r: remove_mandatory(r, "a"))
    update_rules(tmp_path, lambda r: set_offer(r, "ux", DAY))
    update_rules(tmp_path, lambda r: set_subscription(r, "events/plan", "v1"))
    rules, problems = _read(tmp_path)
    assert rules.mandatory == ("team/b",)
    assert dict(rules.offer) == {"ux": DAY}
    assert dict(rules.subscribe) == {"events/plan": "v1"}
    assert dict(rules.domains) == {"web": "Web."}
    assert "extra = 1" in path.read_text()

    update_rules(tmp_path, lambda r: set_offer(r, "ux", None))
    update_rules(tmp_path, lambda r: set_subscription(r, "events/plan", None))
    rules, _ = _read(tmp_path)
    assert not rules.offer and not rules.subscribe

    path.write_text('mandatory = "oops"\n')
    with pytest.raises(ValueError, match="malformed"):
        update_rules(tmp_path, lambda r: add_mandatory(r, "c"))
    assert path.read_text() == 'mandatory = "oops"\n'


COMMENTED = """\
# Rules of the design team.
mandatory = [
    "a",  # why a
    # about b
    "b",
]

# Other teams
[offer]
ux = 2026-12-01  # asked for by events

[subscribe]
"events/plan" = "v1"  # for the parties

# Domains
[domains.web]
description = "Web."  # short
"""


def test_update_keeps_comments_in_place(tmp_path: Path) -> None:
    """
    Ensure an edit changes only the lines it is about, and that new entries
    do not slip under the comment that heads the next table.
    """
    path = tmp_path / "catalog.toml"
    path.write_text(COMMENTED)
    update_rules(tmp_path, lambda r: add_mandatory(r, "c"))
    update_rules(tmp_path, lambda r: set_offer(r, "type", DAY))
    update_rules(tmp_path, lambda r: set_subscription(r, "events/plan", "v2"))
    update_rules(tmp_path, lambda r: set_subscription(r, "legal/law", "v1"))
    expected = COMMENTED
    for old, new in {
        '    "b",\n': '    "b",\n    "c",\n',
        "by events\n": "by events\ntype = 2026-12-23\n",
        '"v1"  # for the parties\n': (
            '"v2"  # for the parties\n"legal/law" = "v1"\n'
        ),
    }.items():
        expected = expected.replace(old, new)
    assert path.read_text() == expected

    update_rules(tmp_path, lambda r: remove_mandatory(r, "a"))
    text = path.read_text()
    assert "# about b" in text and "# why a" not in text

    path.write_text('# Domains\n[domains.web]\ndescription = "Web."\n')
    update_rules(tmp_path, lambda r: add_mandatory(r, "a"))
    assert path.read_text() == (
        'mandatory = ["a"]\n\n# Domains\n[domains.web]\ndescription = "Web."\n'
    )


@pytest.mark.parametrize(
    "text",
    [
        "",
        "mandatory = []\n[offer]\n[subscribe]\n",
        'mandatory = ["a", "a"]\noffer = {ux = 2026-12-01}\n',
        'offer.ux = 2026-12-01\n[domains.web]\ndescription = "W."\n',
        'subscribe."events/plan" = "v1"\n[offer]\nux = 2026-12-01',
        '[domains.web]\ndescription = "W."\n[offer]\nux = 2026-12-01',
        'mandatory = [\n  "a" # last\n]\n[offer]\n"ux" = 2026-12-01\n',
    ],
)
def test_update_handles_every_way_to_write_the_rules(
    tmp_path: Path, text: str
) -> None:
    """Ensure adding and removing work however the file is laid out."""
    (tmp_path / "catalog.toml").write_text(text)
    update_rules(tmp_path, lambda r: add_mandatory(r, "team/b"))
    update_rules(tmp_path, lambda r: set_offer(r, "type", DAY))
    update_rules(tmp_path, lambda r: set_offer(r, "ux", DAY))
    update_rules(tmp_path, lambda r: set_subscription(r, "events/plan", "v2"))
    update_rules(tmp_path, lambda r: remove_mandatory(r, "a"))
    rules, problems = _read(tmp_path)
    assert not problems
    assert rules.mandatory == ("team/b",)
    assert dict(rules.offer) == {"ux": DAY, "type": DAY}
    assert dict(rules.subscribe) == {"events/plan": "v2"}

    update_rules(tmp_path, lambda r: remove_mandatory(r, "team/b"))
    update_rules(tmp_path, lambda r: set_offer(r, "ux", None))
    update_rules(tmp_path, lambda r: set_offer(r, "type", None))
    update_rules(tmp_path, lambda r: set_subscription(r, "events/plan", None))
    assert _read(tmp_path)[0] == CatalogRules(domains=rules.domains)


def test_update_refuses_a_wrong_edit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure text that lost something else is never written."""
    path = tmp_path / "catalog.toml"
    path.write_text(COMMENTED)
    monkeypatch.setattr(
        "app.catalog_rules._edited", lambda text, new: 'mandatory = ["z"]\n'
    )
    with pytest.raises(RuntimeError, match="not changed"):
        update_rules(tmp_path, lambda r: add_mandatory(r, "c"))
    assert path.read_text() == COMMENTED


def test_concurrent_updates_do_not_lose_changes(tmp_path: Path) -> None:
    """Ensure writers are serialised: every added address survives."""
    names = [f"kit-{i}" for i in range(12)]
    threads = [
        threading.Thread(
            target=update_rules,
            args=(tmp_path, lambda r, n=n: add_mandatory(r, n)),
        )
        for n in names
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(_read(tmp_path)[0].mandatory) == sorted(names)


def test_pure_changes_validate_their_input() -> None:
    """Ensure invalid addresses and kit names are refused."""
    with pytest.raises(ValueError):
        add_mandatory(CatalogRules(), "a/b/c")
    with pytest.raises(ValueError):
        set_offer(CatalogRules(), "Not A Kit", DAY)


def _write_kit(root: Path, name: str) -> None:
    instr = root / name / "v1" / "instructions"
    instr.mkdir(parents=True)
    (instr / "invariant.md").write_text("## Rules\n\nDo.\n")
    (instr / "index.toml").write_text(
        f'summary = "Rules for {name}."\n\n[[sections]]\n'
        'file = "invariant.md"\ntitle = "Rules"\ngloss = "g"\n'
        "always_load = true\n"
    )


def test_only_company_wide_mandatory_kits_are_always_selected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Ensure the public selection flags the mandatory kits of company-wide
    layers, and not those a team layer lists.
    """
    company, team = tmp_path / "company", tmp_path / "design"
    for root, kit in ((company, "tone"), (team, "brand")):
        _write_kit(root, kit)
        _write_kit(root, "other")
    (company / "catalog.toml").write_text('mandatory = ["tone", "design/x"]\n')
    (team / "catalog.toml").write_text('mandatory = ["brand"]\n')
    layers = [
        KitLayerConfig(name="company", path=company),
        KitLayerConfig(name="design", path=team, role="design-team"),
    ]
    settings = SimpleNamespace(
        effective_layers=layers, private_kits_root=tmp_path / "private"
    )
    monkeypatch.setattr("app.kits.get_settings", lambda: settings)
    monkeypatch.setattr("app.private_kits.get_settings", lambda: settings)

    assert company_mandatory(layers) == {"tone"}
    docs, _ = build_documents(None)
    assert {d.name for d in docs if d.always_select} == {"tone"}
