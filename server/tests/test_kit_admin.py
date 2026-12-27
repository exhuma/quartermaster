"""
Tests for the kit service layer and the read routes of ``/api/kits``.

These exercise ``app.services.kit_service`` against a temporary kits root.
For the writes of the skill import the central guarantees are: a malformed
write is rejected and leaves the on-disk catalog untouched, and after any
successful one the catalog still loads through the existing read path
(``app.kits``).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app import kits as kits_mod
from app.kits import (
    KitConflictError,
    KitNotFoundError,
    KitValidationError,
)
from app.services import kit_service as svc
from app.services.kit_service import SectionInput
from app.storage.kit_writes import KitPathError


@pytest.fixture()
def kits_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(
        "app.kits.get_settings",
        lambda: type("S", (), {"kits_root": tmp_path})(),
    )
    return tmp_path


def _manifest(**overrides) -> dict:
    base: dict = {"requires_tools": ["git.tag"]}
    base.update(overrides)
    return base


def _sections() -> list[SectionInput]:
    return [
        SectionInput(
            file="invariant.md",
            title="Invariants",
            gloss="Core rules",
            always_load=True,
            body="# Invariants\n\nAlways do the right thing.\n",
        ),
        SectionInput(
            file="details.md",
            title="Details",
            gloss="The details",
            always_load=False,
            body="# Details\n\nMore text.\n",
        ),
    ]


def _root() -> Path:
    return kits_mod.get_settings().kits_root


def _create(name: str = "module-test") -> dict:
    return svc.create_kit(
        name=name,
        applicability=_manifest(),
        summary="A test kit.",
        sections=_sections(),
        root=_root(),
    )


# ---------------------------------------------------------------------------
# create_kit
# ---------------------------------------------------------------------------


def test_create_kit_round_trips_through_read_path(kits_root: Path) -> None:
    _create()
    names = [k["name"] for k in svc.list_kits()]
    assert "module-test" in names
    # The existing read path can load the freshly written kit.
    outline = kits_mod.read_kit_outline("module-test")
    assert outline["summary"] == "A test kit."
    assert [s["id"] for s in outline["sections"]] == ["invariant", "details"]
    assert "Always do the right thing" in kits_mod.read_kit("module-test")


def test_create_kit_rejects_invalid_manifest_without_writing(
    kits_root: Path,
) -> None:
    bad = _manifest(requires_tools="yes")
    with pytest.raises(KitValidationError):
        svc.create_kit(
            name="module-bad",
            applicability=bad,
            summary="x",
            sections=_sections(),
            root=_root(),
        )
    # Nothing was committed.
    assert not (kits_root / "module-bad").exists()
    assert "module-bad" not in [k["name"] for k in svc.list_kits()]


def test_create_kit_requires_a_section(kits_root: Path) -> None:
    with pytest.raises(KitValidationError):
        svc.create_kit(
            name="module-empty",
            applicability=_manifest(),
            summary="x",
            sections=[],
            root=_root(),
        )
    assert not (kits_root / "module-empty").exists()


def test_create_kit_conflict(kits_root: Path) -> None:
    _create()
    with pytest.raises(KitConflictError):
        _create()


def test_create_kit_rejects_unsafe_name(kits_root: Path) -> None:
    with pytest.raises(KitPathError):
        svc.create_kit(
            name="../evil",
            applicability=_manifest(),
            summary="x",
            sections=_sections(),
            root=_root(),
        )


# ---------------------------------------------------------------------------
# applicability
# ---------------------------------------------------------------------------


def test_create_kit_without_applicability(kits_root: Path) -> None:
    """Ensure a kit can be created without a manifest."""
    svc.create_kit(
        name="module-bare",
        applicability={},
        summary="x",
        sections=_sections(),
        root=_root(),
    )
    assert not (kits_root / "module-bare" / "applicability.json").exists()
    assert svc.get_applicability("module-bare") == {}


def test_get_applicability_unknown_kit(kits_root: Path) -> None:
    with pytest.raises(KitNotFoundError):
        svc.get_applicability("module-missing")


# ---------------------------------------------------------------------------
# sections
# ---------------------------------------------------------------------------


def test_quotes_in_a_title_survive(kits_root: Path) -> None:
    # Titles with quotes must survive the hand-rolled TOML emitter.
    title = 'He said "hi" \\ ok'
    svc.create_kit(
        name="module-quoted",
        applicability={},
        summary="x",
        sections=[SectionInput("quoted.md", title, "g", False, "x\n")],
        root=_root(),
    )
    outline = kits_mod.read_kit_outline("module-quoted")
    assert [s["title"] for s in outline["sections"]] == [title]


# ---------------------------------------------------------------------------
# versions
# ---------------------------------------------------------------------------


def test_create_version(kits_root: Path) -> None:
    _create()
    versions = svc.create_version(
        "module-test",
        "v2",
        summary="Second major.",
        sections=[
            SectionInput(
                file="invariant.md",
                title="Invariants",
                gloss="g",
                always_load=True,
                body="# v2\n",
            )
        ],
        root=_root(),
    )
    assert versions == ["v1", "v2"]
    assert "# v2" in kits_mod.read_kit("module-test", "v2")
    # Latest resolves to v2.
    assert svc.get_kit_detail("module-test")["latest_version"] == "v2"


def test_create_version_conflict(kits_root: Path) -> None:
    _create()
    with pytest.raises(KitConflictError):
        svc.create_version(
            "module-test",
            "v1",
            summary="dup",
            sections=_sections(),
            root=_root(),
        )


def test_create_version_unknown_kit(kits_root: Path) -> None:
    with pytest.raises(KitNotFoundError):
        svc.create_version(
            "module-ghost",
            "v2",
            summary="x",
            sections=_sections(),
            root=_root(),
        )


# ---------------------------------------------------------------------------
# HTTP router (auth-free app to isolate routing + status mapping)
# ---------------------------------------------------------------------------


@pytest.fixture()
def client(kits_root: Path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.main import _register_exception_handlers
    from app.media_types import VENDOR_MEDIA_TYPE
    from app.routers import kits_admin, search

    app = FastAPI()
    app.include_router(kits_admin.router)
    app.include_router(search.router)
    _register_exception_handlers(app)
    # The router enforces the vendor Accept type; send it by default.
    return TestClient(app, headers={"Accept": VENDOR_MEDIA_TYPE})


def test_api_list_and_get(client) -> None:
    _create()
    assert "module-test" in [k["name"] for k in client.get("/api/kits").json()]
    assert client.get("/api/kits/module-test").json()["latest_version"] == "v1"


def test_api_get_section(client) -> None:
    _create()
    got = client.get("/api/kits/module-test/versions/v1/sections/details")
    assert "More text." in got.json()["body"]


def test_api_suggests_kits_for_a_task(client) -> None:
    _create()
    resp = client.get("/api/kit-suggestions", params={"task": "a test kit"})
    assert [k["name"] for k in resp.json()["kits"]] == ["module-test"]
    assert client.get("/api/kit-suggestions?task=").status_code == 422


def test_api_unknown_kit_is_404(client) -> None:
    assert client.get("/api/kits/module-ghost").status_code == 404


def test_api_outline_changelog_applicability(client) -> None:
    _create()
    outline = client.get("/api/kits/module-test/versions/v1/outline").json()
    assert [s["id"] for s in outline["sections"]] == ["invariant", "details"]
    assert outline["domains"] == []
    cl = client.get("/api/kits/module-test/changelog").json()
    assert "changelog" in cl
    app = client.get("/api/kits/module-test/applicability").json()
    assert app == {"requires_tools": ["git.tag"]}


def test_api_compare_versions(client) -> None:
    _create()
    svc.create_version(
        "module-test", "v2", summary="x", sections=_sections(), root=_root()
    )
    resp = client.get("/api/kits/module-test/compare?from=v1&to=v2")
    assert resp.status_code == 200
    assert "user_facing_warning" in resp.json()


def test_api_response_uses_vendor_content_type(client) -> None:
    from app.media_types import VENDOR_MEDIA_TYPE

    resp = client.get("/api/kits")
    assert resp.status_code == 200
    assert resp.headers["content-type"] == VENDOR_MEDIA_TYPE


def test_api_rejects_plain_json_accept(client) -> None:
    resp = client.get("/api/kits", headers={"Accept": "application/json"})
    assert resp.status_code == 406
    assert "vnd.instructions" in resp.json()["detail"]


def test_api_rejects_wildcard_accept(client) -> None:
    resp = client.get("/api/kits", headers={"Accept": "*/*"})
    assert resp.status_code == 406
