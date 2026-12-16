"""
Tests for catalog domains (``app.domains``): the layered registry, kit
domain tags at serve time, and the kit write path that checks them.

All run over small synthetic layered catalogs.
"""

from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import KitLayerConfig
from app.domains import Domain, load_registry
from app.kits import KitValidationError, read_kit_outline
from app.private_kits import private_root_for
from app.retrieval_documents import build_documents
from app.services import kit_service


def _write_domains(root: Path, descriptions: dict[str, str]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "domains.toml").write_text(
        "".join(
            f'[domains.{domain_id}]\ndescription = "{text}"\n\n'
            for domain_id, text in descriptions.items()
        )
    )


def _write_kit(root: Path, name: str, domains_line: str = "") -> Path:
    instr = root / name / "v1" / "instructions"
    instr.mkdir(parents=True)
    (instr / "invariant.md").write_text("## Invariants\n\nRules.\n")
    (instr / "index.toml").write_text(
        f'summary = "Rules for {name}."\n{domains_line}\n\n'
        "[[sections]]\n"
        'file = "invariant.md"\ntitle = "Invariants"\n'
        'gloss = "Core rules"\nalways_load = true\n'
    )
    (root / name / "CHANGELOG.md").write_text("## v1\n\nInitial.\n")
    return instr


@pytest.fixture()
def layers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """Two public layers, base then overlay, and a private overlay root."""
    base, overlay = tmp_path / "base", tmp_path / "overlay"
    base.mkdir()
    overlay.mkdir()
    settings = SimpleNamespace(
        effective_layers=[
            KitLayerConfig(name="base", path=base, readonly=False),
            KitLayerConfig(name="overlay", path=overlay, readonly=False),
        ],
        private_kits_root=tmp_path / "private",
    )
    monkeypatch.setattr("app.kits.get_settings", lambda: settings)
    monkeypatch.setattr("app.private_kits.get_settings", lambda: settings)
    return SimpleNamespace(base=base, overlay=overlay)


def test_registry_merges_layers_in_order_private_last(layers) -> None:
    """
    Ensure a later layer replaces an earlier layer's description of a
    domain, and a caller's private overlay adds domains for that caller only.
    """
    _write_domains(layers.base, {"networks": "Base.", "transit": "Buses."})
    _write_domains(layers.overlay, {"networks": "Overlay."})
    _write_domains(private_root_for("alice"), {"baking": "Bread."})

    alice, problems = load_registry("alice")
    public, _ = load_registry(None)

    assert alice == {
        "baking": Domain("baking", "Bread.", private=True),
        "networks": Domain("networks", "Overlay."),
        "transit": Domain("transit", "Buses."),
    }
    assert problems == []
    assert sorted(public) == ["networks", "transit"]


def test_selection_ignores_bad_domain_data_with_warnings(layers) -> None:
    """
    Ensure a kit naming an undeclared domain is still served without that
    tag, and a malformed domains.toml declares nothing, each with a catalog
    warning.
    """
    _write_domains(layers.base, {"networks": "Networks."})
    (layers.overlay / "domains.toml").write_text('[domains.Bad]\nx = "y"\n')
    _write_kit(layers.base, "net-kit", 'domains = ["networks", "baking"]')

    docs, warnings = build_documents(None)

    assert [(d.name, d.domains) for d in docs] == [("net-kit", ("networks",))]
    first, second = (w["error"] for w in warnings)
    assert first.startswith("domains.toml of layer 'overlay' is ignored")
    assert "(net-kit)" in second and ": baking;" in second


def test_section_write_keeps_declared_domain_tags(layers) -> None:
    """
    Ensure rewriting a kit's index for a section write keeps its domains.
    """
    _write_domains(layers.overlay, {"networks": "Networks."})
    _write_kit(layers.overlay, "net-kit", 'domains = ["networks"]')

    kit_service.put_section(
        "net-kit", "v1", "extra", "Extra", "More", False, ""
    )

    assert read_kit_outline("net-kit", "v1", subject=None)["domains"] == [
        "networks"
    ]


@pytest.mark.parametrize(
    "domains_line",
    ['domains = ["baking"]', 'domains = "networks"'],
    ids=["undeclared", "malformed"],
)
def test_section_write_rejects_bad_domain_tags(
    layers, domains_line: str
) -> None:
    """
    Ensure a section write to a kit naming an undeclared domain, or with a
    malformed domains value, is refused and changes nothing.
    """
    _write_domains(layers.overlay, {"networks": "Networks."})
    instr = _write_kit(layers.overlay, "net-kit", domains_line)
    before = (instr / "index.toml").read_text()

    with pytest.raises(KitValidationError, match="domain"):
        kit_service.put_section(
            "net-kit", "v1", "extra", "Extra", "More", False, ""
        )

    assert (instr / "index.toml").read_text() == before
    assert not (instr / "extra.md").exists()
