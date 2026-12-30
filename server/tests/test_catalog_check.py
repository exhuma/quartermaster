"""
Tests for the catalog check command (``app.catalog_check``) on small
synthetic catalogs.
"""

import json
from pathlib import Path

import pytest

from app.catalog_check import main

_ALPHA = "Terraform infrastructure modules for cloud networking and storage"
_BETA = "Kubernetes operators for stateful database clusters on bare metal"


def _kit(
    root: Path,
    name: str,
    summary: str,
    *,
    version: str = "v1",
    section: str = "invariant",
    always_load: bool = True,
    manifest: dict | None = None,
    domains: str = "[]",
) -> None:
    instr = root / name / version / "instructions"
    instr.mkdir(parents=True)
    (instr / f"{section}.md").write_text("## Rules\n\nDo it.\n")
    (instr / "index.toml").write_text(
        f"summary = {json.dumps(summary)}\n"
        f"domains = {domains}\n\n"
        "[[sections]]\n"
        f'file = "{section}.md"\n'
        'title = "Rules"\n'
        'gloss = "The rules"\n'
        f"always_load = {str(always_load).lower()}\n"
    )
    if manifest is not None:
        (root / name / "applicability.json").write_text(json.dumps(manifest))


@pytest.fixture()
def catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """An empty catalog."""
    root = tmp_path / "kits"
    root.mkdir()
    monkeypatch.delenv("QM_KNOWN_TOOLS_FILE", raising=False)
    return root


def _run(root: Path, capsys: pytest.CaptureFixture[str], *args: str) -> tuple:
    code = main(["--kits-root", str(root), "--json", *args])
    return code, json.loads(capsys.readouterr().out)


def _codes(report: dict, severity: str) -> list[tuple[str, str]]:
    return [(f["kit"], f["code"]) for f in report[severity]]


def test_clean_catalog_passes(catalog, capsys) -> None:
    """
    Ensure a healthy catalog reports no errors and no warnings.
    """
    _kit(catalog, "infra", _ALPHA)
    _kit(catalog, "operators", _BETA)

    code, report = _run(catalog, capsys)

    assert code == 0
    assert (report["kits"], report["majors"]) == (2, 2)
    assert report["errors"] == [] and report["warnings"] == []


def test_ignored_file_is_a_warning(catalog, capsys) -> None:
    """
    Ensure Markdown in a file folder is reported, and hidden files are not.
    """
    _kit(catalog, "infra", _ALPHA)
    scripts = catalog / "infra" / "v1" / "scripts"
    scripts.mkdir()
    for name in ("run.sh", "notes.md", ".DS_Store"):
        (scripts / name).write_text("x")

    code, report = _run(catalog, capsys)

    assert code == 0
    [finding] = report["warnings"]
    assert finding["code"] == "file-ignored"
    assert "scripts/notes.md" in finding["message"]


def test_broken_index_is_an_error(catalog, capsys) -> None:
    """
    Ensure a major whose index.toml does not parse fails with the loader's
    message.
    """
    _kit(catalog, "infra", _ALPHA)
    _kit(catalog, "broken", _BETA)
    (catalog / "broken" / "v1" / "instructions" / "index.toml").write_text("=")

    code, report = _run(catalog, capsys)

    assert code == 1
    assert _codes(report, "errors") == [("broken/v1", "broken-kit")]
    assert report["errors"][0]["message"]


def test_domain_problems_are_errors(catalog, capsys) -> None:
    """
    Ensure a domain tag no catalog.toml declares and a malformed domains
    value are errors, and a declared tag is not.
    """
    (catalog / "catalog.toml").write_text(
        '[domains.networks]\ndescription = "Network operations."\n'
    )
    _kit(catalog, "infra", _ALPHA, domains='["networks"]')
    _kit(catalog, "operators", _BETA, domains='["networks", "baking"]')
    _kit(catalog, "malformed", "Release notes for desktop apps", domains="1")

    code, report = _run(catalog, capsys)

    assert code == 1
    assert _codes(report, "errors") == [
        ("malformed/v1", "broken-kit"),
        ("*", "unknown-domain"),
    ]
    assert "declares: baking;" in report["errors"][1]["message"]


def test_rules_problems_are_reported(catalog, capsys) -> None:
    """
    Ensure the rules file is checked: a malformed part and naming a kit the
    folder does not hold are errors; always_select is a warning.
    """
    _kit(catalog, "infra", _ALPHA, manifest={"always_select": True})
    (catalog / "catalog.toml").write_text(
        'mandatory = ["infra", "elsewhere"]\n'
        "[offer]\nghost = 2026-12-01\n[domains.Bad]\n"
    )

    code, report = _run(catalog, capsys)

    assert code == 1
    assert _codes(report, "errors") == [
        ("catalog.toml", "catalog-file"),
        ("catalog.toml", "unknown-kit"),
    ]
    assert "domains" in report["errors"][0]["message"]
    assert "elsewhere, ghost" in report["errors"][1]["message"]
    [warning] = report["warnings"]
    assert "'mandatory' in catalog.toml" in warning["message"]


def test_offered_kits_are_named(catalog, capsys) -> None:
    """
    Ensure authors see which kits their folder offers, with several files:
    those with a day, and every kit once one file offers all.
    """
    _kit(catalog, "infra", _ALPHA)
    _kit(catalog, "operators", _BETA)
    (catalog / "catalog.toml").write_text("[offer]\ninfra = 2026-12-01\n")
    code, report = _run(catalog, capsys)
    assert (code, report["offered"]) == (0, ["infra"])

    (catalog / "more").mkdir()
    (catalog / "more" / "catalog.toml").write_text('offer = "all"\n')
    main(["--kits-root", str(catalog)])
    text = capsys.readouterr().out
    assert "Offered to other spaces: infra, operators" in text


def test_unservable_majors_are_errors(catalog, capsys) -> None:
    """
    Ensure invalid skill names, a SKILL section and bad manifests are
    reported with their reason.
    """
    _kit(catalog, "Bad_Name", _ALPHA)
    _kit(catalog, "clash", _BETA, section="SKILL", always_load=False)
    _kit(catalog, "badjson", "Another description of something else entirely")
    (catalog / "badjson" / "applicability.json").write_text("{")

    code, report = _run(catalog, capsys)

    assert code == 1
    errors = {(f["kit"], f["code"]): f["message"] for f in report["errors"]}
    assert "cannot be the name" in errors[("Bad_Name", "kit-name")]
    assert "SKILL.md" in errors[("clash", "skill")]
    assert ("badjson/v1", "broken-kit") in errors


def test_warnings_for_manifest_and_description(
    catalog, capsys, tmp_path, monkeypatch
) -> None:
    """
    Ensure obsolete trait keys, unknown tools and weak descriptions warn
    without failing the run.
    """
    tools = tmp_path / "tools.txt"
    tools.write_text("mail.send\n")
    monkeypatch.setenv("QM_KNOWN_TOOLS_FILE", str(tools))
    _kit(
        catalog,
        "infra",
        _ALPHA,
        manifest={"languages": ["python"], "requires_tools": ["mail.send"]},
    )
    _kit(catalog, "short", "Tiny")
    _kit(catalog, "long", "word " * 300)
    _kit(
        catalog,
        "tools",
        _BETA,
        manifest={"requires_tools": ["mail.send", "x.unknown"]},
    )

    code, report = _run(catalog, capsys)

    assert code == 0
    assert report["errors"] == []
    assert set(_codes(report, "warnings")) == {
        ("*", "ignored-keys"),
        ("short", "description-short"),
        ("long", "description-truncated"),
        ("tools", "unknown-tools"),
    }


def test_quality_findings_warn_and_fail_when_strict(catalog, capsys) -> None:
    """
    Ensure near-duplicate descriptions warn, and are errors with --strict.
    """
    _kit(catalog, "infra-a", _ALPHA)
    _kit(catalog, "infra-b", _ALPHA + " today")

    code, report = _run(catalog, capsys)
    assert code == 0
    assert ("infra-a", "near-duplicate") in _codes(report, "warnings")

    code, report = _run(catalog, capsys, "--strict")
    assert code == 1
    assert ("infra-a", "near-duplicate") in _codes(report, "errors")


def test_self_probe_failure_is_reported(catalog, capsys, monkeypatch) -> None:
    """
    Ensure a kit that its own description does not retrieve is flagged.
    """
    _kit(catalog, "infra", _ALPHA)
    monkeypatch.setattr("app.catalog_check.retrieve", lambda *a, **k: [])

    code, report = _run(catalog, capsys)

    assert code == 0
    assert _codes(report, "warnings") == [("infra", "self-probe")]


def test_text_output_and_missing_root(catalog, capsys) -> None:
    """
    Ensure the text report names kit and problem, and a missing root fails.
    """
    _kit(catalog, "short", "Tiny")

    code = main(["--kits-root", str(catalog)])
    out = capsys.readouterr().out
    assert code == 0
    assert "1 kits, 1 majors" in out and "short v1: [description-short]" in out

    assert main(["--kits-root", str(catalog / "missing")]) == 1


def test_empty_catalog_is_an_error(catalog, capsys) -> None:
    """
    Ensure a root without kits fails.
    """
    code, report = _run(catalog, capsys)

    assert code == 1
    assert _codes(report, "errors") == [("*", "no-content")]
