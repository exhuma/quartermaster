"""Tests for kit version pins: caller pins, pin profiles and their precedence.

Pins reach the server from two sources: the caller's own ``pins``/``pin``
arguments (from its system prompt or a repo's ``.quartermaster.toml``) and
the operator's server-side pin profiles, matched by a token claim. These
tests cover the profiles file, each source on its own, and how they combine
with the unpinned policy and the version-policy floor.
"""

from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from app.catalog_folder import CatalogFolder, SpaceCatalog
from app.config import PinProfile, Settings, load_pin_profiles_from_toml
from app.kits import resolve_effective_version
from app.visibility import VisibleCatalog, VisibleKit, folder_catalog
from tests.catalogs import signed_in, write_kit

_PLATFORM_CLAIMS = {"azp": "assistant-platform"}


@pytest.fixture()
def kit(tmp_path: Path) -> VisibleKit:
    write_kit(tmp_path, "kit-alpha", versions=("v1", "v2", "v3"))
    (found,) = folder_catalog(tmp_path).kits
    return found


def _profile(**fields: Any) -> PinProfile:
    data: dict[str, Any] = {
        "name": "platform",
        "match": {"claim": "azp", "value": "assistant-platform"},
    }
    data.update(fields)
    return PinProfile.model_validate(data)


def _use_settings(
    monkeypatch: pytest.MonkeyPatch,
    *,
    profiles: list[PinProfile] | None = None,
    unpinned_policy: str = "earliest",
    version_policy: dict[str, Any] | None = None,
) -> None:
    settings = SimpleNamespace(
        unpinned_policy=unpinned_policy,
        pin_profiles=profiles or [],
        version_policy=lambda: version_policy or {},
    )
    monkeypatch.setattr("app.kits.get_settings", lambda: settings)


@pytest.fixture()
def platform_caller() -> Iterator[None]:
    """Bind the claims of a caller the ``platform`` profile matches."""
    with signed_in("svc-1", **_PLATFORM_CLAIMS):
        yield


# --- Profiles file ----------------------------------------------------------


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "pin-profiles.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_load_pin_profiles_parses_profiles_in_order(tmp_path: Path) -> None:
    """Ensure profiles are parsed with match, policy and pins, in file order."""
    path = _write(
        tmp_path,
        "[[profiles]]\n"
        'name = "platform"\n'
        'match = { claim = "azp", value = "assistant-platform" }\n'
        'unpinned = "latest"\n'
        "[profiles.pins]\n"
        'module-fastapi = "v2"\n'
        "\n[[profiles]]\n"
        'name = "team"\n'
        'match = { claim = "groups", value = "team-a" }\n',
    )
    profiles = load_pin_profiles_from_toml(path)
    assert [p.name for p in profiles] == ["platform", "team"]
    assert profiles[0].unpinned == "latest"
    assert profiles[0].pins == {"module-fastapi": "v2"}
    assert profiles[1].unpinned is None
    assert profiles[1].pins == {}


def test_load_pin_profiles_empty_file_has_no_profiles(tmp_path: Path) -> None:
    """Ensure a file without profiles yields an empty list."""
    assert load_pin_profiles_from_toml(_write(tmp_path, "")) == []


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("[[profiles]\n", "not valid TOML"),
        ('[kits]\nx = "v1"\n', "unknown top-level keys"),
        ('profiles = "x"\n', "array of tables"),
        (
            '[[profiles]]\nname = "p"\nunpinned = "latest"\n',
            "#0 is invalid",
        ),
        (
            '[[profiles]]\nname = "p"\n'
            'match = { claim = "azp", value = "x" }\nunpinned = "newest"\n',
            "#0 is invalid",
        ),
        (
            '[[profiles]]\nname = "p"\n'
            'match = { claim = "azp", value = "x" }\n'
            '[profiles.pins]\nkit = "2"\n',
            "#0 is invalid",
        ),
        (
            '[[profiles]]\nname = "p"\n'
            'match = { claim = "azp", value = "x" }\nextra = 1\n',
            "#0 is invalid",
        ),
        (
            '[[profiles]]\nname = "p"\n'
            'match = { claim = "azp", value = "x" }\n'
            '[[profiles]]\nname = "p"\n'
            'match = { claim = "azp", value = "y" }\n',
            "duplicate profile name 'p'",
        ),
    ],
)
def test_load_pin_profiles_rejects_malformed_files(
    tmp_path: Path, text: str, message: str
) -> None:
    """Ensure a malformed profiles file fails with a message naming it."""
    with pytest.raises(ValueError, match=message):
        load_pin_profiles_from_toml(_write(tmp_path, text))


def test_load_pin_profiles_missing_file_fails(tmp_path: Path) -> None:
    """Ensure a configured but missing profiles file is an error."""
    with pytest.raises(ValueError, match="missing file"):
        load_pin_profiles_from_toml(tmp_path / "nope.toml")


def test_settings_parse_pin_profiles_at_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure Settings loads the profiles file when it is constructed."""
    path = _write(
        tmp_path,
        '[[profiles]]\nname = "p"\nmatch = { claim = "azp", value = "x" }\n',
    )
    monkeypatch.setenv("QM_PIN_PROFILES_FILE", str(path))
    settings = Settings(
        auth_disabled=True,
        resource_base_url="http://localhost",
    )
    assert [p.name for p in settings.pin_profiles] == ["p"]


def test_settings_reject_broken_pin_profiles_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure a broken profiles file stops Settings construction."""
    monkeypatch.setenv("QM_PIN_PROFILES_FILE", str(tmp_path / "nope.toml"))
    with pytest.raises(ValueError, match="QM_PIN_PROFILES_FILE"):
        Settings(
            auth_disabled=True,
            resource_base_url="http://localhost",
        )


# --- Profile matching -------------------------------------------------------


def test_profile_matches_claim_value() -> None:
    """Ensure a profile matches a caller whose claim has the value."""
    assert _profile().matches(_PLATFORM_CLAIMS)


def test_profile_matches_list_claim_containing_value() -> None:
    """Ensure a list-valued claim matches when it contains the value."""
    profile = _profile(match={"claim": "groups", "value": "team-a"})
    assert profile.matches({"groups": ["team-b", "team-a"]})


@pytest.mark.parametrize(
    "claims",
    [{}, {"azp": "other-client"}, {"sub": "assistant-platform"}],
)
def test_profile_does_not_match_other_callers(claims: dict[str, Any]) -> None:
    """Ensure a missing or different claim does not match."""
    assert not _profile().matches(claims)


# --- Each source on its own -------------------------------------------------


def test_earliest_policy_serves_oldest(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure ``earliest`` serves the oldest major and names the newest."""
    _use_settings(monkeypatch)
    result = resolve_effective_version(kit)
    assert (result.version, result.pinned) == ("v1", False)
    assert result.note == "v1 is not the newest; v3 is available."


def test_latest_policy_serves_newest(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure ``latest`` serves the newest major and says nothing."""
    _use_settings(monkeypatch, unpinned_policy="latest")
    result = resolve_effective_version(kit)
    assert (result.version, result.note, result.pinned) == (
        "v3",
        None,
        False,
    )


def test_caller_pin_without_any_file_or_profile(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure a caller pin alone selects its major, no file involved."""
    _use_settings(monkeypatch)
    result = resolve_effective_version(kit, pin="v2")
    assert (result.version, result.note, result.pinned) == (
        "v2",
        "v2 is not the newest; v3 is available.",
        True,
    )


def test_profile_pin_applies_to_matching_caller(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch, platform_caller: None
) -> None:
    """Ensure a matching profile's pin selects its major."""
    _use_settings(monkeypatch, profiles=[_profile(pins={"kit-alpha": "v2"})])
    result = resolve_effective_version(kit)
    assert (result.version, result.note, result.pinned) == (
        "v2",
        "v2 is not the newest; v3 is available.",
        True,
    )


def test_profile_ignored_for_other_callers(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure a caller the profile does not match gets the default policy."""
    _use_settings(monkeypatch, profiles=[_profile(pins={"kit-alpha": "v2"})])
    with signed_in("u", azp="ide"):
        result = resolve_effective_version(kit)
    assert (result.version, result.pinned) == ("v1", False)


def test_profile_unpinned_latest_serves_latest(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch, platform_caller: None
) -> None:
    """Ensure a profile's ``unpinned = "latest"`` overrides the default."""
    _use_settings(monkeypatch, profiles=[_profile(unpinned="latest")])
    result = resolve_effective_version(kit)
    assert result.version == "v3"


def test_profile_unpinned_earliest_overrides_latest_default(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch, platform_caller: None
) -> None:
    """Ensure a profile's ``earliest`` wins over a ``latest`` default."""
    _use_settings(
        monkeypatch,
        profiles=[_profile(unpinned="earliest")],
        unpinned_policy="latest",
    )
    result = resolve_effective_version(kit)
    assert result.version == "v1"


def test_profile_without_unpinned_keeps_deployment_default(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch, platform_caller: None
) -> None:
    """Ensure a profile without ``unpinned`` keeps the deployment default."""
    _use_settings(monkeypatch, profiles=[_profile()], unpinned_policy="latest")
    assert resolve_effective_version(kit).version == "v3"


# --- Combinations -----------------------------------------------------------


def test_caller_pin_beats_profile_pin(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch, platform_caller: None
) -> None:
    """Ensure the caller's pin wins over a matching profile's pin."""
    _use_settings(monkeypatch, profiles=[_profile(pins={"kit-alpha": "v2"})])
    result = resolve_effective_version(kit, pin="v3")
    assert (result.version, result.pinned) == ("v3", True)


def test_caller_pin_beats_profile_latest_policy(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch, platform_caller: None
) -> None:
    """Ensure a caller pin holds a kit back under a ``latest`` profile."""
    _use_settings(monkeypatch, profiles=[_profile(unpinned="latest")])
    assert resolve_effective_version(kit, pin="v1").version == "v1"


def test_explicit_version_beats_every_pin(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch, platform_caller: None
) -> None:
    """Ensure an explicit version wins over caller and profile pins."""
    _use_settings(monkeypatch, profiles=[_profile(pins={"kit-alpha": "v2"})])
    result = resolve_effective_version(kit, version="v1", pin="v3")
    assert (result.version, result.note, result.pinned) == (
        "v1",
        None,
        False,
    )


def test_first_matching_profile_wins(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch, platform_caller: None
) -> None:
    """Ensure only the first matching profile applies."""
    first = _profile(name="first", pins={"kit-alpha": "v2"})
    second = _profile(name="second", pins={"kit-alpha": "v3"})
    _use_settings(monkeypatch, profiles=[first, second])
    assert resolve_effective_version(kit).version == "v2"


def test_invalid_caller_pin_falls_back_to_unpinned_policy(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch, platform_caller: None
) -> None:
    """Ensure an invalid caller pin skips the profile pin and is flagged."""
    profile = _profile(pins={"kit-alpha": "v2"}, unpinned="latest")
    _use_settings(monkeypatch, profiles=[profile])
    result = resolve_effective_version(kit, pin="v9")
    assert (result.version, result.pinned) == ("v3", False)
    assert result.note is not None
    assert "pinned v9 is not available" in result.note


def test_invalid_profile_pin_is_flagged(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch, platform_caller: None
) -> None:
    """Ensure a profile pin to a missing major yields a note."""
    _use_settings(monkeypatch, profiles=[_profile(pins={"kit-alpha": "v9"})])
    result = resolve_effective_version(kit)
    assert result.version == "v1"
    assert result.note is not None
    assert "pinned v9 is not available" in result.note


def test_policy_floor_lifts_profile_unpinned_pick(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch, platform_caller: None
) -> None:
    """Ensure the min_version floor still applies to an unpinned pick."""
    _use_settings(
        monkeypatch,
        profiles=[_profile(unpinned="earliest")],
        version_policy={"kit-alpha": {"min_version": "v2", "deprecated": []}},
    )
    result = resolve_effective_version(kit)
    assert result.version == "v2"


def test_policy_floor_does_not_lift_profile_pin(
    kit: VisibleKit, monkeypatch: pytest.MonkeyPatch, platform_caller: None
) -> None:
    """Ensure a profile pin is served as is, like a caller pin."""
    _use_settings(
        monkeypatch,
        profiles=[_profile(pins={"kit-alpha": "v1"})],
        version_policy={"kit-alpha": {"min_version": "v2", "deprecated": []}},
    )
    assert resolve_effective_version(kit).version == "v1"


def test_rules_and_pins_mean_one_kit_or_all_of_a_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, platform_caller: None
) -> None:
    """Ensure the operator's rule for ``space/kit`` comes before the one for
    every kit of the name, and a caller's bare pin means neither of two."""
    spaces = {}
    for space in ("design", "events", "legal"):
        write_kit(tmp_path / space, "kit-alpha", versions=("v1", "v2", "v3"))
        spaces[space] = SpaceCatalog([CatalogFolder(tmp_path / space)])
    kits = VisibleCatalog(spaces).kits
    _use_settings(
        monkeypatch,
        profiles=[_profile(pins={"design/kit-alpha": "v3"})],
        version_policy={
            "kit-alpha": {"min_version": "v2"},
            "legal/kit-alpha": {"min_version": "v3"},
        },
    )

    def served(pins: dict[str, str]) -> list[str]:
        return [resolve_effective_version(k, pins=pins).version for k in kits]

    assert served({"kit-alpha": "v1"}) == ["v3", "v2", "v3"]
    assert served({"events/kit-alpha": "v1"}) == ["v3", "v1", "v3"]
