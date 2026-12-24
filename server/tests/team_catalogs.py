"""Kit layers of several teams, and callers who are in some of them."""

from __future__ import annotations

import json
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path

import pytest

from app.config import get_settings
from app.identity import reset_identity, set_identity

ADMIN = "ai-skill-admin"
EDITOR = "ai-skill-editor"

#: The day the offers of :func:`write_rules` were made.
OFFERED = "2026-12-01"


def write_kit(
    layer: Path, name: str, text: str, versions: tuple[str, ...] = ("v1",)
) -> None:
    """Write a kit whose title, gloss, summary and texts all say *text*."""
    for version in versions:
        folder = layer / name / version / "instructions"
        folder.mkdir(parents=True)
        (folder / "rules.md").write_text(f"## Rules\n\nAlways {text}.\n")
        (folder / "more.md").write_text(f"## More\n\nSometimes {text}.\n")
        (folder / "index.toml").write_text(
            f'summary = "How to {text}, {version}."\n\n'
            f'[[sections]]\nfile = "rules.md"\ntitle = "Rules: {text}"\n'
            f'gloss = "When you {text}."\nalways_load = true\n\n'
            f'[[sections]]\nfile = "more.md"\ntitle = "More: {text}"\n'
            f'gloss = "Before you {text}."\nalways_load = false\n'
        )
    entries = "".join(
        f"## {v}\n\n### Added\n\n- {text} {v}\n\n" for v in versions
    )
    (layer / name / "CHANGELOG.md").write_text(f"# Changelog\n\n{entries}")
    (layer / name / "applicability.json").write_text(json.dumps({}))


def write_rules(
    layer: Path,
    *,
    offer: Sequence[str] = (),
    subscribe: Mapping[str, str] | None = None,
) -> None:
    """Write a ``catalog.toml`` with these offers and subscriptions."""
    lines = ["[offer]", *(f"{kit} = {OFFERED}" for kit in offer)]
    lines += ["[subscribe]"]
    lines += [
        f'"{kit}" = "{major}"' for kit, major in (subscribe or {}).items()
    ]
    (layer / "catalog.toml").write_text("\n".join(lines) + "\n")


def configure_layers(
    monkeypatch: pytest.MonkeyPatch,
    root: Path,
    roles: Mapping[str, str | None],
    extras: Mapping[str, str] | None = None,
    **settings: str,
) -> dict[str, Path]:
    """
    Point the settings at one kit layer per entry of *roles*, in that order.

    :param root: Folder the layers and the config file are created in.
    :param roles: Layer name to the role of its team, ``None`` for a
        company-wide layer.
    :param extras: More lines of the layers file for a layer, by name, e.g.
        ``'title = "Design"\nreadonly = true\n'``.
    :returns: The layer roots by name.
    """
    config = []
    for name, role in roles.items():
        (root / name).mkdir(parents=True)
        config.append(f'[[layer]]\nname = "{name}"\npath = "{name}"\n')
        if role is not None:
            config.append(f'role = "{role}"\n')
        config.append((extras or {}).get(name, ""))
    layers_file = root / "layers.toml"
    layers_file.write_text("".join(config))
    monkeypatch.setenv("QM_KIT_LAYERS_FILE", str(layers_file))
    monkeypatch.setenv("QM_PRIVATE_KITS_ROOT", str(root / "private-kits"))
    monkeypatch.setenv("QM_EMBEDDINGS_ENABLED", "false")
    for key, value in settings.items():
        monkeypatch.setenv(f"QM_{key}", value)
    get_settings.cache_clear()
    return {name: root / name for name in roles}


@contextmanager
def signed_in(*roles: str, sub: str | None = "somebody") -> Iterator[None]:
    """Run the block as a caller holding *roles*."""
    tokens = set_identity(sub, sub, roles=roles)
    try:
        yield
    finally:
        reset_identity(tokens)
