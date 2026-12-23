"""
Tests for catalog domains (``app.domains``): the layered registry, kit
domain tags at serve time, the kit write path that checks them, and
matching a caller's context against the domains.

All run over small synthetic layered catalogs and stub embedders.
"""

from pathlib import Path
from types import SimpleNamespace

import pytest

from app import retrieval_index
from app.config import KitLayerConfig
from app.domains import Domain, MatchRule, load_registry, match_domains
from app.kits import KitValidationError, read_kit_outline
from app.private_kits import private_root_for
from app.retrieval_documents import build_documents
from app.services import kit_service


def _write_domains(root: Path, descriptions: dict[str, str]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "catalog.toml").write_text(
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
    tag, and a malformed domains table declares nothing, each with a catalog
    warning.
    """
    _write_domains(layers.base, {"networks": "Networks."})
    (layers.overlay / "catalog.toml").write_text('[domains.Bad]\nx = "y"\n')
    _write_kit(layers.base, "net-kit", 'domains = ["networks", "baking"]')

    docs, warnings = build_documents(None)

    assert [(d.name, d.domains) for d in docs] == [("net-kit", ("networks",))]
    first, second = (w["error"] for w in warnings)
    assert first.startswith("catalog.toml of layer 'overlay' ignores 'domains'")
    assert "(net-kit)" in second and ": baking;" in second


def test_section_write_keeps_declared_domain_tags(layers) -> None:
    """
    Ensure rewriting a kit's index for a section write keeps its domains.
    """
    _write_domains(layers.overlay, {"networks": "Networks."})
    _write_kit(layers.overlay, "net-kit", 'domains = ["networks"]')

    kit_service.put_section(
        "net-kit",
        "v1",
        "extra",
        "Extra",
        "More",
        False,
        "",
        root=layers.overlay,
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
            "net-kit",
            "v1",
            "extra",
            "Extra",
            "More",
            False,
            "",
            root=layers.overlay,
        )

    assert (instr / "index.toml").read_text() == before
    assert not (instr / "extra.md").exists()


_DOMAINS = [
    Domain("network-operations", "Routers, customer VPNs and internet access."),
    Domain("software-development", "Web APIs, backend services and apps."),
    Domain(
        "transit-operations", "Bus routes, timetables and the tram network."
    ),
]


class _AxisEmbedder:
    """A stub embedder: one axis per domain word, so cosines are exact."""

    model_id = "axis-stub"
    _axes = ("routers", "backend", "bus")

    def encode(self, texts: list[str]) -> list[list[float]]:
        return [
            [float(word in text.lower()) for word in self._axes] + [0.5]
            for text in texts
        ]


class _FailingEmbedder:
    model_id = "failing-stub"

    def encode(self, texts: list[str]) -> list[list[float]]:
        raise RuntimeError("model gone")


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        ("We run the routers of an ISP.", ["network-operations"]),
        # "network" names one domain's text and another's name: the best
        # BM25 score wins alone.
        ("Our network team runs routers.", ["network-operations"]),
        ("We bake bread.", []),
        ("Bus routers.", ["network-operations", "transit-operations"]),
    ],
    ids=["one", "best-only", "none", "tie"],
)
def test_keywords_match_the_best_domain_without_embeddings(
    context: str, expected: list[str]
) -> None:
    """
    Ensure that without an embedder a context matches the domain sharing
    the most keyword weight with it (all of them on a tie), and none when
    it shares no keyword.
    """
    retrieval_index.clear_caches()
    matched = match_domains(context, _DOMAINS, rule=MatchRule(0.9, 0.0))
    assert list(matched) == expected


@pytest.mark.parametrize(
    ("context", "rule", "expected"),
    [
        # Two domains at ~0.745 each, the third at ~0.149.
        (
            "Routers and a backend.",
            MatchRule(min_score=0.7, max_gap=0.05),
            ["network-operations", "software-development"],
        ),
        ("Routers and a backend.", MatchRule(min_score=0.8, max_gap=0.5), []),
        # One domain at 1.0, the others at 0.2: above the floor, too far.
        (
            "Routers of an ISP.",
            MatchRule(min_score=0.1, max_gap=0.5),
            ["network-operations"],
        ),
    ],
    ids=["even", "below-floor", "beyond-gap"],
)
def test_embeddings_match_domains_by_floor_and_gap(
    tmp_path: Path, context: str, rule: MatchRule, expected: list[str]
) -> None:
    """
    Ensure that with an embedder a domain matches when its cosine
    similarity to the context reaches the floor and lies within the gap
    below the best domain's: every domain the context fits about equally,
    none when the best is below the floor, not one far below the best.
    """
    retrieval_index.clear_caches()
    matched = match_domains(
        context,
        _DOMAINS,
        rule=rule,
        embedder=_AxisEmbedder(),
        cache_dir=tmp_path,
    )
    assert list(matched) == expected


def test_failed_embedding_falls_back_to_keywords(tmp_path: Path) -> None:
    """Ensure an embedder failure never breaks matching: keywords decide."""
    retrieval_index.clear_caches()
    matched = match_domains(
        "We run the routers of an ISP.",
        _DOMAINS,
        rule=MatchRule(0.99, 0.0),
        embedder=_FailingEmbedder(),
        cache_dir=tmp_path,
    )
    assert list(matched) == ["network-operations"]
