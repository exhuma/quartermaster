"""Tests for the operator version policy: parsing and effect."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.config import load_version_policy_from_toml
from app.kits import resolve_effective_version
from app.visibility import folder_catalog
from tests.catalogs import write_kit


def test_load_version_policy_parses_kits_table(tmp_path: Path) -> None:
    policy_file = tmp_path / "policy.toml"
    policy_file.write_text(
        '[kits.module-auth-oidc]\nmin_version = "v2"\ndeprecated = ["v1"]\n',
        encoding="utf-8",
    )
    policy = load_version_policy_from_toml(policy_file)
    assert policy["module-auth-oidc"]["min_version"] == "v2"
    assert policy["module-auth-oidc"]["deprecated"] == ["v1"]


def test_load_version_policy_missing_file_is_empty(tmp_path: Path) -> None:
    assert load_version_policy_from_toml(tmp_path / "nope.toml") == {}


@pytest.mark.parametrize(
    ("unpinned", "policy", "version", "note"),
    [
        (
            "earliest",
            {"min_version": "v2", "deprecated": ["v1"]},
            "v2",
            "v2 is not the newest; v3 is available.",
        ),
        (
            "earliest",
            {"min_version": None, "deprecated": ["v1"]},
            "v1",
            "v1 is deprecated; v3 is available.",
        ),
        (
            "latest",
            {"min_version": "v2", "deprecated": []},
            "v3",
            None,
        ),
        (
            "earliest",
            {"min_version": None, "deprecated": ["v3"]},
            "v1",
            "v1 is not the newest; v2 is available.",
        ),
    ],
)
def test_policy_shapes_unpinned_version_and_note(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    unpinned: str,
    policy: dict,
    version: str,
    note: str | None,
) -> None:
    """Ensure majors the operator ruled out are not offered, nor served below
    ``min_version``."""

    class _Settings:
        unpinned_policy = unpinned
        pin_profiles: list = []

        def version_policy(self) -> dict:
            return {"kit-alpha": policy}

    monkeypatch.setattr("app.kits.get_settings", lambda: _Settings())
    write_kit(tmp_path, "kit-alpha", versions=("v1", "v2", "v3"))
    (kit,) = folder_catalog(tmp_path).kits
    result = resolve_effective_version(kit)
    assert (result.version, result.note) == (version, note)
