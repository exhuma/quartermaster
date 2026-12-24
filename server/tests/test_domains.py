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
from app.domain_matching import MatchRule, match_domains
from app.domains import Domain, load_registry
from app.kits import KitValidationError, read_kit_outline
from app.private_kits import private_root_for
from app.retrieval_documents import build_documents
from app.services import kit_service
from tests.word_embedder import WordEmbedder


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
    Domain("network-operations", "Customer VPNs, and internet access."),
    Domain("software-development", "Apps: web APIs, front ends."),
    Domain("transit-operations", "Bus routes and timetables."),
    Domain("home-cooking", "Dinner recipes and shopping."),
]


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        ("We run routers.", ["network-operations"]),
        ("A web API.", ["software-development"]),
        ("Bus routers.", ["network-operations", "transit-operations"]),
        # As close to its own domain as to the everyday field about cooking.
        ("Plan dinner.", ["home-cooking"]),
        ("We bake bread.", []),
    ],
    ids=["one", "another", "two", "everyday-domain", "none"],
)
def test_a_context_fits_the_domains_it_is_closest_to(
    tmp_path: Path, context: str, expected: list[str]
) -> None:
    """Ensure a context fits every domain it is about, and none when it is
    about something else."""
    retrieval_index.clear_caches()
    matched = match_domains(
        context,
        _DOMAINS,
        rule=MatchRule(0.1, 0.05, 0.1),
        embedder=WordEmbedder(),
        cache_dir=tmp_path,
    )
    assert matched is not None
    assert list(matched) == expected


def test_the_best_phrase_of_a_description_counts(tmp_path: Path) -> None:
    """Ensure a context about one thing of a long list is as close to the
    domain as if the list had nothing else."""
    retrieval_index.clear_caches()

    def score(description: str) -> float:
        matched = match_domains(
            "A web API.",
            [Domain("shop", description)],
            rule=MatchRule(0.1, 0.0, 0.1),
            embedder=WordEmbedder(),
            cache_dir=tmp_path,
        )
        assert matched is not None
        return matched["shop"].score

    assert score("Web APIs.") == score("Bus lines: web APIs, dinner, routers.")


class _Angles:
    """A stub embedder with chosen similarities to the context."""

    model_id = "angles-stub"
    _cosines = {"near": 0.9, "far": 0.7}

    def encode(self, texts: list[str]) -> list[list[float]]:
        vectors = []
        for text in texts:
            word = text.partition(":")[0]
            cosine = {"context": 1.0, **self._cosines}.get(word, 0.6)
            vectors.append([cosine, (1 - cosine**2) ** 0.5])
        return vectors


@pytest.mark.parametrize(
    ("rule", "sure", "unsure"),
    [
        (MatchRule(0.0, 0.25, 0.05), ["near", "far"], []),
        (MatchRule(0.0, 0.25, 0.15), ["near"], ["far"]),
        (MatchRule(0.0, 0.15, 0.05), ["near"], ["far"]),
        (MatchRule(0.0, 0.15, 0.15), ["near"], []),
        (MatchRule(0.15, 0.25, 0.2), ["near"], []),
        (MatchRule(0.35, 0.25, 0.4), [], []),
        (MatchRule(0.05, 0.15, 0.05), ["near"], []),
    ],
    ids=[
        "both-clear",
        "low-score",
        "distant",
        "distant-and-low-score",
        "below-the-least-score",
        "none",
        "no-unsure-step",
    ],
)
def test_the_settings_say_how_close_a_domain_must_be(
    tmp_path: Path, rule: MatchRule, sure: list[str], unsure: list[str]
) -> None:
    """Ensure the lead over the everyday fields (here 0.3 and 0.1) and the
    distance to the closest domain (0.2) decide between a clear match, one
    the agent has to judge, and none."""
    retrieval_index.clear_caches()
    matched = match_domains(
        "context",
        [Domain("near", "Near."), Domain("far", "Far.")],
        rule=rule,
        embedder=_Angles(),
        cache_dir=tmp_path,
    )
    assert matched is not None
    assert [i for i, match in matched.items() if match.sure] == sure
    assert [i for i, match in matched.items() if not match.sure] == unsure
