"""
Files that cannot be read never break a request.

Whoever may write into a team's catalog can put anything there. The members of
other teams notice nothing of it, those of the team see what is wrong, and
nobody gets a server error.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

from app.catalog_files import MAX_FILE_BYTES
from app.catalog_rules import CatalogRules, read_rules, update_rules
from app.config import get_settings
from app.kits import visible_catalog
from app.main import create_app, mcp
from app.media_types import VENDOR_MEDIA_TYPE
from app.skills import catalog as skills_catalog
from app.visibility import Caller
from tests.team_catalogs import (
    EDITOR,
    configure_layers,
    signed_in,
    write_kit,
    write_rules,
)

DEEP = b"x = " + b"[" * 3000
LONG_NUMBER = b"x = " + b"1" * 5000 + b"\n"
TOO_LARGE = b"# " + b"x" * MAX_FILE_BYTES + b"\nmandatory = []\n"
NO_UTF8 = b"\xff\xfe\xfa base"

ALPHA = ("alpha-role", EDITOR)
#: Surfaces that read every kit or every rules file the caller may see.
READS = (
    "/api/kits",
    "/api/kits/base-kit",
    "/api/search?q=base",
    "/api/kit-suggestions?task=prepare+a+base",
    "/api/teams",
    "/api/company-catalog",
    "/api/company-catalog/mandatory-candidates",
    "/api/metrics/overview",
)


@pytest.fixture()
def layers(
    tmp_path: Path, provider: Any, monkeypatch: pytest.MonkeyPatch
) -> Iterator[dict[str, Path]]:
    """A company-wide layer and two teams, of which beta subscribes to
    a kit of alpha."""
    layers = configure_layers(
        monkeypatch,
        tmp_path,
        {"company": None, "alpha": "alpha-role", "beta": "beta-role"},
        OIDC_ISSUER=provider.keycloak,
        OIDC_AUDIENCE="quartermaster",
        APP_TOKENS_PATH=str(tmp_path / "tokens.json"),
        METRICS_LOCAL_DB_PATH=str(tmp_path / "metrics.db"),
        WEBUI_DIST="/nonexistent",
    )
    write_kit(layers["company"], "base-kit", "prepare a base")
    write_kit(layers["alpha"], "offered-kit", "prepare an offered base")
    write_kit(layers["beta"], "beta-kit", "prepare a beta base")
    write_rules(layers["alpha"], offer=["offered-kit"])
    write_rules(layers["beta"], subscribe={"alpha/offered-kit": "v1"})
    yield layers
    skills_catalog.clear_cache()
    get_settings.cache_clear()


@pytest.fixture()
def get(layers: dict[str, Path], provider: Any) -> Iterator[Callable[..., Any]]:
    """Return ``get(url, *roles)``; it does not raise server errors."""
    headers = {"User-Agent": "Mozilla/5.0", "Accept": VENDOR_MEDIA_TYPE}
    client = TestClient(
        create_app(), headers=headers, raise_server_exceptions=False
    )

    def request(url: str, *roles: str) -> Any:
        token = provider.keycloak_token(realm_access={"roles": list(roles)})
        return client.get(url, headers={"Authorization": f"Bearer {token}"})

    yield request


def _call(tool: str, arguments: dict[str, Any], *roles: str) -> Any:
    async def call() -> Any:
        async with Client(mcp) as client:
            return await client.call_tool(tool, arguments, raise_on_error=False)

    with signed_in(*roles):
        return asyncio.run(call())


@pytest.mark.parametrize(
    "content",
    [DEEP, LONG_NUMBER, TOO_LARGE, NO_UTF8],
    ids=["deep", "long-number", "too-large", "no-utf8"],
)
def test_a_rules_file_breaks_no_request(
    layers: dict[str, Path], get: Callable[..., Any], content: bytes
) -> None:
    """Ensure a rules file that cannot be parsed counts as empty, that only
    the team hears of it, briefly, and that no change is written into it."""
    before = [get(url, "beta-role").json() for url in READS[1:2]]
    path = layers["alpha"] / "catalog.toml"
    path.write_bytes(content)

    for roles in ((), ("beta-role",), ALPHA):
        for url in READS:
            assert get(url, *roles).status_code == 200, (roles, url)
        result = _call("resolve_kits", {"task": "prepare a base"}, *roles)
        assert not result.is_error
        told = [w["error"] for w in result.data["warnings"]]
        assert bool(told) == (roles == ALPHA)
    assert [get(url, "beta-role").json() for url in READS[1:2]] == before

    (problem,) = get("/api/teams/alpha", *ALPHA).json()["problems"]
    assert problem.startswith("catalog.toml of layer 'alpha' is ignored: it ")
    assert len(problem) < 400
    with pytest.raises(ValueError, match=r"^catalog.toml is ") as refused:
        update_rules(layers["alpha"], lambda _: CatalogRules(("alpha-kit",)))
    assert len(str(refused.value)) < 400
    assert path.read_bytes() == content


def test_the_size_limit_is_named_and_a_change_stays_below_it(
    tmp_path: Path,
) -> None:
    """Ensure the problem says how large the file may be, and that an edit
    does not turn a readable file into one that is ignored."""
    path = tmp_path / "catalog.toml"
    path.write_bytes(TOO_LARGE)
    _, (problem,) = read_rules(tmp_path, layer="a", company_wide=False)
    assert "larger than 256 KB" in problem

    path.write_bytes(b"#" * (MAX_FILE_BYTES - 1) + b"\n")
    assert read_rules(tmp_path, layer="a", company_wide=False)[1] == []
    with pytest.raises(ValueError, match="larger than 256 KB"):
        update_rules(tmp_path, lambda _: CatalogRules(("some-kit",)))


def _instructions(layer: Path, kit: str) -> Path:
    return layer / kit / "v1" / "instructions"


@pytest.mark.parametrize(
    ("file", "content"),
    [
        ("v1/instructions/index.toml", DEEP),
        ("v1/instructions/index.toml", LONG_NUMBER),
        ("applicability.json", b"[" * 200_000),
        ("applicability.json", b'{"x": ' + b"[" * 100 + b"]" * 100 + b"}"),
        ("v1/instructions/more.md", NO_UTF8),
        ("v1/instructions/rules.md", NO_UTF8),
    ],
    ids=[
        "deep-index",
        "long-number",
        "deep-manifest",
        "nested-manifest",
        "no-utf8",
        "no-utf8-always-loaded",
    ],
)
@pytest.mark.parametrize(
    ("layer", "kit"), [("alpha", "offered-kit"), ("company", "base-kit")]
)
def test_a_kit_that_cannot_be_loaded(
    layers: dict[str, Path],
    get: Callable[..., Any],
    layer: str,
    kit: str,
    file: str,
    content: bytes,
) -> None:
    """Ensure it breaks nobody's requests, does not exist for a team that
    subscribes to it, and is listed as broken to those who own it."""
    assert "offered-kit" in [
        k["name"] for k in get(READS[0], "beta-role").json()
    ]
    (layers[layer] / kit / file).write_bytes(content)

    for roles in (("beta-role",), ALPHA):
        for url in READS:
            if url != "/api/kits/base-kit" or layer != "company":
                assert get(url, *roles).status_code == 200, (roles, url)
        result = _call("resolve_kits", {"task": "prepare a base"}, *roles)
        assert not result.is_error
        assert kit not in [k["name"] for k in result.data["kits"]]

    listed = {k["name"]: k for k in get("/api/kits", *ALPHA).json()}
    assert listed[kit]["broken"]
    assert 0 < len(listed[kit]["error"]) < 400
    page = f"/api/kits/layers/{layer}/{kit}"
    for url in (page, f"{page}/versions/v1/outline", f"{page}/changelog"):
        assert get(url, *ALPHA).status_code in (200, 409), url

    if layer == "alpha":
        others = [k["name"] for k in get("/api/kits", "beta-role").json()]
        assert kit not in others
        gone = get(page, "beta-role")
        assert gone.status_code == 404
        assert gone.json() == {"detail": "Kit layer not found: 'alpha'"}
        assert _call("get_kit", {"name": kit}, "beta-role").is_error
        assert not _call(
            "resolve_kits", {"task": "prepare a base"}, "beta-role"
        ).data["warnings"]


def test_a_repaired_section_brings_the_offered_kit_back(
    layers: dict[str, Path],
) -> None:
    """Ensure the check of a section file is repeated when it changes."""
    member = Caller(None, frozenset({"beta-role"}))
    section = _instructions(layers["alpha"], "offered-kit") / "more.md"
    good = section.read_bytes()
    for content, there in ((NO_UTF8, False), (good, True)):
        section.write_bytes(content)
        kit = visible_catalog(member).find("alpha/offered-kit")
        assert (kit is not None) == there


def test_a_pinned_major_that_cannot_be_loaded_is_left_out(
    layers: dict[str, Path],
) -> None:
    """Ensure one bad older major of an own kit does not fail the answer
    with all the others, and other majors stay in use."""
    write_kit(layers["company"], "old-kit", "prepare a base", ("v1", "v2"))
    (_instructions(layers["company"], "old-kit") / "more.md").write_bytes(
        NO_UTF8
    )
    arguments = {"task": "prepare a base"}
    names = [k["name"] for k in _call("resolve_kits", arguments).data["kits"]]
    assert {"base-kit", "old-kit"} <= set(names)
    pinned = _call("resolve_kits", {**arguments, "pins": {"old-kit": "v1"}})
    assert not pinned.is_error
    assert [k["name"] for k in pinned.data["kits"]] == [
        n for n in names if n != "old-kit"
    ]
