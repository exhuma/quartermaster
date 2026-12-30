"""
Kits served as MCP skills (SEP-2640), driven over a real FastMCP connection.

Covers ``skills/list``, ``skills/get`` and ``resources/read`` with an
in-memory client: the skills methods exist only on the modern (2026-07-28)
protocol, while ``resources/read`` works on both eras. The wire shapes are
validated against the extension's published JSON schema, vendored as
``tests/fixtures/ext-skills-beta-schema.json`` from
``modelcontextprotocol/ext-skills`` (``schema/beta/schema.json`` at commit
``c040fe23ec084fbb540390f994a50c8c75e72f7b``).
"""

import asyncio
import base64
import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import jsonschema
import pytest
from fastmcp import Client
from fastmcp.skills.client import SkillsClientExtension
from mcp.shared.exceptions import MCPError
from purveyor.sync.content import StoredFile

from app import resolver, selection_metrics
from app.kits import files_of
from app.main import mcp
from app.observability import local_store
from app.skills import catalog as skills_catalog
from app.visibility import folder_catalog
from tests.catalogs import READER, Spaces, signed_in, write_prompt

_FIXTURES = Path(__file__).parent / "fixtures"
GUIDE_URI = "skill://using-quartermaster/SKILL.md"
_SCHEMA_PATH = _FIXTURES / "ext-skills-beta-schema.json"


def _write_major(root: Path, kit: str, version: str, marker: str) -> None:
    """Write one kit major: an always-load and an on-demand section."""
    instr = root / kit / version / "instructions"
    instr.mkdir(parents=True)
    (instr / "invariant.md").write_text(
        f"## Invariants\n\nKeep it layered ({marker}).\n", encoding="utf-8"
    )
    (instr / "testing.md").write_text(
        f"## Testing\n\nUse pytest ({marker}).\n", encoding="utf-8"
    )
    (instr / "index.toml").write_text(
        f'summary = "{kit} {version}."\n\n'
        '[[sections]]\nfile = "invariant.md"\ntitle = "Invariants"\n'
        'gloss = "Core rules."\nalways_load = true\n\n'
        '[[sections]]\nfile = "testing.md"\ntitle = "Testing"\n'
        'gloss = "How to test."\nalways_load = false\n',
        encoding="utf-8",
    )
    manifest = {"requires_tools": ["mail.send"]}
    (root / kit / "applicability.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )


@pytest.fixture()
def catalog(spaces: Spaces, monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """A space with a kit of two majors."""
    folder = spaces.folder()
    _write_major(folder, "kit-alpha", "v1", "alpha one")
    _write_major(folder, "kit-alpha", "v2", "alpha two")
    spaces.sync()
    qm = SimpleNamespace(skills_listing="none")
    monkeypatch.setattr("app.skills.provider.get_settings", lambda: qm)
    monkeypatch.setattr(resolver, "_settings_or_none", lambda: None)
    return SimpleNamespace(folder=folder, sync=spaces.sync, settings=qm)


def _modern() -> Client:
    return Client(mcp, extensions=[SkillsClientExtension()])


def _as(user: str, coro: Any) -> Any:
    """Run *coro* with *user* as the connected caller."""
    with signed_in(user):
        return asyncio.run(coro)


async def _get(uri: str) -> dict[str, Any]:
    async with _modern() as client:
        result = await client.get_skill_mcp(uri)
    return result.model_dump(by_alias=True, exclude_none=True, mode="json")


async def _list() -> dict[str, Any]:
    async with _modern() as client:
        result = await client.list_skills_mcp()
    return result.model_dump(by_alias=True, exclude_none=True, mode="json")


async def _read(uri: str, client: Client | None = None) -> str:
    async with client or _modern() as connected:
        contents = await connected.read_resource(uri)
    return contents[0].text  # type: ignore[union-attr]


async def _read_all(uris: list[str]) -> dict[str, bytes]:
    async with _modern() as client:
        out = {}
        for uri in uris:
            contents = await client.read_resource(uri)
            out[uri] = contents[0].text.encode("utf-8")  # type: ignore
    return out


def _schema_validator(definition: str) -> jsonschema.Draft202012Validator:
    schema = json.loads(_SCHEMA_PATH.read_text(encoding="utf-8"))
    return jsonschema.Draft202012Validator(
        {"$ref": f"#/$defs/{definition}", "$defs": schema["$defs"]}
    )


# ---------------------------------------------------------------------------
# skills/get and resources/read
# ---------------------------------------------------------------------------


def test_get_describes_every_file_of_a_kit_major(catalog) -> None:
    """
    Ensure skills/get lists SKILL.md and each on-demand section file.
    """
    result = _as(READER, _get("skill://v2/kit-alpha/SKILL.md"))

    assert [r["uri"] for r in result["skill"]["resources"]] == [
        "skill://v2/kit-alpha/SKILL.md",
        "skill://v2/kit-alpha/testing.md",
    ]


def test_get_frontmatter_names_kit_major_and_tools(catalog) -> None:
    """
    Ensure the entry's frontmatter carries kit name, summary and metadata.
    """
    result = _as(READER, _get("skill://v1/kit-alpha/SKILL.md"))

    assert result["skill"]["frontmatter"] == {
        "name": "kit-alpha",
        "description": "kit-alpha v1.",
        "metadata": {"version": "v1", "requires-tools": "mail.send"},
    }


def test_digests_and_sizes_match_the_served_bytes(catalog) -> None:
    """
    Ensure every advertised digest and size describes what a read returns.
    """
    entry = _as(READER, _get("skill://v2/kit-alpha/SKILL.md"))["skill"]
    uris = [r["uri"] for r in entry["resources"]]
    served = _as(READER, _read_all(uris))

    assert {r["uri"]: (r["digest"], r["size"]) for r in entry["resources"]} == {
        uri: ("sha256:" + hashlib.sha256(data).hexdigest(), len(data))
        for uri, data in served.items()
    }


def test_section_file_matches_get_kit_text(catalog) -> None:
    """
    Ensure a section file is the text get_kit returns for that section.
    """
    text = _as(READER, _read("skill://v2/kit-alpha/testing.md"))

    assert text == "## Testing\n\nUse pytest (alpha two).\n"


def test_skill_md_inlines_always_load_and_links_the_rest(catalog) -> None:
    """
    Ensure SKILL.md carries the always-load text and links other sections.
    """
    text = _as(READER, _read("skill://v1/kit-alpha/SKILL.md"))

    assert "Keep it layered (alpha one)." in text
    assert "- [Testing](testing.md): How to test." in text


def test_unknown_skill_is_invalid_params(catalog) -> None:
    """
    Ensure skills/get on an unknown skill fails with -32602.
    """
    with pytest.raises(MCPError) as excinfo:
        _as(READER, _get("skill://v9/kit-alpha/SKILL.md"))

    assert excinfo.value.error.code == -32602


def test_kit_with_invalid_manifest_is_not_a_skill(catalog) -> None:
    """
    Ensure a kit left out of selection for a bad manifest is not served.
    """
    (catalog.folder / "kit-alpha" / "applicability.json").write_text(
        '{"requires_tools": "yes"}', encoding="utf-8"
    )
    catalog.sync()

    with pytest.raises(MCPError) as excinfo:
        _as(READER, _get("skill://v2/kit-alpha/SKILL.md"))

    assert excinfo.value.error.code == -32602


def test_get_on_a_section_uri_is_invalid_params(catalog) -> None:
    """
    Ensure skills/get only accepts a skill's SKILL.md URI.
    """
    with pytest.raises(MCPError) as excinfo:
        _as(READER, _get("skill://v2/kit-alpha/testing.md"))

    assert excinfo.value.error.code == -32602


def test_resource_read_works_on_the_handshake_era(catalog) -> None:
    """
    Ensure clients without the Skills extension can still read the files.
    """
    text = _as(
        READER,
        _read("skill://v2/kit-alpha/testing.md", Client(mcp, mode="legacy")),
    )

    assert "alpha two" in text


def test_a_changed_section_is_served_after_a_sync(catalog) -> None:
    """
    Ensure a section read before does not stay in the cache.
    """
    uri = "skill://v2/kit-alpha/testing.md"
    _as(READER, _read(uri))
    section = catalog.folder / "kit-alpha" / "v2" / "instructions"
    (section / "testing.md").write_text("## Testing\n\nEdited.\n")
    catalog.sync()

    assert _as(READER, _read(uri)) == "## Testing\n\nEdited.\n"


def test_unchanged_kit_is_generated_once(catalog, monkeypatch) -> None:
    """
    Ensure repeated requests, a sync without changes and one of another
    space reuse the generated skill.
    """
    calls: list[tuple[str, str]] = []
    real = skills_catalog.render_kit_skill

    def counting(kit: Any, version: str) -> Any:
        calls.append((kit.name, version))
        return real(kit, version)

    monkeypatch.setattr(skills_catalog, "render_kit_skill", counting)
    for space in ("crew", "crew", "other"):
        _as(READER, _get("skill://v2/kit-alpha/SKILL.md"))
        catalog.sync(space, files=None)

    assert calls == [("kit-alpha", "v2")]


# ---------------------------------------------------------------------------
# Listing
# ---------------------------------------------------------------------------


def test_listing_names_only_the_guide_by_default(catalog) -> None:
    """
    Ensure skills/list advertises the guide on using the server, and no kit
    unless the deployment opts in.
    """
    assert [s["uri"] for s in _as(READER, _list())["skills"]] == [GUIDE_URI]


def test_unlisted_skill_stays_gettable(catalog) -> None:
    """
    Ensure skills/get serves a skill that skills/list does not advertise.
    """
    result = _as(READER, _get("skill://v1/kit-alpha/SKILL.md"))

    assert result["skill"]["uri"] == "skill://v1/kit-alpha/SKILL.md"


def test_listing_all_lists_every_visible_major(catalog) -> None:
    """
    Ensure QM_SKILLS_LISTING=all lists each kit major the caller can see.
    """
    catalog.settings.skills_listing = "all"

    uris = [s["uri"] for s in _as(READER, _list())["skills"]]

    assert uris == [
        GUIDE_URI,
        "skill://v1/kit-alpha/SKILL.md",
        "skill://v2/kit-alpha/SKILL.md",
    ]


def test_listed_skill_md_is_named_after_the_skill(catalog) -> None:
    """
    Ensure a listed SKILL.md carries the skill name and description.

    SEP-2640 recommends both come from the frontmatter; the listing must
    describe a resource the same way a single read does.
    """
    catalog.settings.skills_listing = "all"

    async def go() -> list[Any]:
        async with _modern() as client:
            return list(await client.list_resources())

    listed = {str(r.uri): r for r in _as(READER, go())}
    skill_md = listed["skill://v2/kit-alpha/SKILL.md"]

    assert (skill_md.name, skill_md.description) == (
        "kit-alpha",
        "kit-alpha v2.",
    )


# ---------------------------------------------------------------------------
# Scripts and other files
# ---------------------------------------------------------------------------

_SCRIPT = "skill://v2/kit-alpha/scripts/check.py"


def _write_file(major: Path, path: str, data: bytes) -> None:
    (major / path).parent.mkdir(parents=True, exist_ok=True)
    (major / path).write_bytes(data)


async def _contents(uri: str) -> list[Any]:
    async with _modern() as client:
        return list(await client.read_resource(uri))


async def _kit_file(kit: str, file: str) -> str:
    async with _modern() as client:
        result = await client.call_tool("get_kit", {"name": kit, "file": file})
    return result.data


def test_script_is_served_as_binary(catalog) -> None:
    """
    Ensure a script reaches the client unchanged as binary content, which a
    client saves instead of showing it to the model.
    """
    _write_file(catalog.folder / "kit-alpha/v2", "scripts/check.py", b"x = 1\n")
    catalog.sync()

    [content] = _as(READER, _contents(_SCRIPT))

    assert base64.b64decode(content.blob) == b"x = 1\n"


def test_skill_lists_its_files(catalog) -> None:
    """
    Ensure SKILL.md links a script and skills/get lists it with its digest.
    """
    data = b"x = 1\n"
    _write_file(catalog.folder / "kit-alpha/v2", "scripts/check.py", data)
    catalog.sync()
    uri = "skill://v2/kit-alpha/SKILL.md"

    listed = {
        r["uri"]: r["digest"]
        for r in _as(READER, _get(uri))["skill"]["resources"]
    }

    assert listed[_SCRIPT] == f"sha256:{hashlib.sha256(data).hexdigest()}"
    assert "[scripts/check.py](scripts/check.py)" in _as(READER, _read(uri))


def test_only_reading_a_script_opens_it(
    catalog, monkeypatch: pytest.MonkeyPatch
) -> None:
    """
    Ensure listing and describing a kit opens none of its scripts, and
    reading one opens no other.
    """
    major = catalog.folder / "kit-alpha/v2"
    _write_file(major, "scripts/check.py", b"x = 1\n")
    _write_file(major, "assets/large.bin", b"large")
    opened: list[str] = []
    real = StoredFile.open

    def noting(file: StoredFile) -> Any:
        if "/scripts/" in file.path or "/assets/" in file.path:
            opened.append(Path(file.path).name)
        return real(file)

    monkeypatch.setattr(StoredFile, "open", noting)
    catalog.settings.skills_listing = "all"
    catalog.sync()

    _as(READER, _list())
    _as(READER, _resolve(_modern(), {"task": "kit-alpha"}))
    _as(READER, _read("skill://v2/kit-alpha/SKILL.md"))
    assert opened == []

    _as(READER, _contents(_SCRIPT))
    _as(READER, _kit_file("kit-alpha", "scripts/check.py"))
    assert opened == ["check.py", "check.py"]


def test_a_changed_script_is_served_after_a_sync(catalog) -> None:
    """
    Ensure a script read before does not stay in the cache.
    """
    major = catalog.folder / "kit-alpha/v2"
    _write_file(major, "scripts/check.py", b"old")
    catalog.sync()
    _as(READER, _contents(_SCRIPT))
    _write_file(major, "scripts/check.py", b"newer")
    catalog.sync()

    [content] = _as(READER, _contents(_SCRIPT))

    assert base64.b64decode(content.blob) == b"newer"


def test_unservable_files_are_unknown(catalog, tmp_path: Path) -> None:
    """
    Ensure a hidden file and Markdown in a file folder are unknown resources,
    and that the kit is still served.
    """
    major = catalog.folder / "kit-alpha/v2"
    for name in (".DS_Store", "notes.md"):
        _write_file(major, f"scripts/{name}", b"x")
    catalog.sync()

    for name in (".DS_Store", "notes.md"):
        with pytest.raises(Exception, match="(?i)unknown|not found"):
            _as(READER, _contents(f"skill://v2/kit-alpha/scripts/{name}"))
    assert "Invariants" in _as(READER, _read("skill://v2/kit-alpha/SKILL.md"))


def test_a_link_in_a_plain_folder_is_not_followed(tmp_path: Path) -> None:
    """
    Ensure the tools for authors do not serve what lies outside the catalog.
    """
    kits = tmp_path / "kits"
    _write_major(kits, "kit-alpha", "v1", "alpha")
    _write_file(kits / "kit-alpha/v1", "scripts/check.py", b"x")
    outside = write_prompt(tmp_path / "outside", "secret")
    (kits / "kit-alpha/v1/scripts/link.py").symlink_to(outside)
    (kits / "prompts").symlink_to(outside.parent)

    catalog = folder_catalog(kits)

    assert catalog.prompts == ()
    (kit,) = catalog.kits
    assert [*files_of(kit, "v1")] == ["scripts/check.py"]


def test_get_kit_returns_a_file_as_text(catalog) -> None:
    """
    Ensure a client without resources gets a script's text from get_kit, and
    an unknown file fails with the names of the files there are.
    """
    _write_file(catalog.folder / "kit-alpha/v2", "scripts/check.py", b"x = 1\n")
    catalog.sync()

    assert _as(READER, _kit_file("kit-alpha", "scripts/check.py")) == "x = 1\n"
    with pytest.raises(Exception, match="scripts/check.py"):
        _as(READER, _kit_file("kit-alpha", "../CHANGELOG.md"))


# ---------------------------------------------------------------------------
# Wire shape
# ---------------------------------------------------------------------------


def test_list_result_matches_the_extension_schema(catalog) -> None:
    """
    Ensure a non-empty skills/list result validates against the schema.
    """
    catalog.settings.skills_listing = "all"
    result = _as(READER, _list())

    _schema_validator("ListSkillsResult").validate(result)


def test_get_result_matches_the_extension_schema(catalog) -> None:
    """
    Ensure a skills/get result validates against the schema.
    """
    result = _as(READER, _get("skill://v2/kit-alpha/SKILL.md"))

    _schema_validator("GetSkillResult").validate(result)


# ---------------------------------------------------------------------------
# resolve_kits
# ---------------------------------------------------------------------------


async def _resolve(
    client: Client, *calls: dict[str, Any], read: str | None = None
) -> list[dict[str, Any]]:
    """Optionally read *read*, then call resolve_kits once per *calls*."""
    out = []
    async with client:
        if read is not None:
            await client.read_resource(read)
        for arguments in calls:
            result = await client.call_tool("resolve_kits", arguments)
            out.append(result.data)
    return out


def _alpha(payload: dict[str, Any]) -> dict[str, Any]:
    return {k["name"]: k for k in payload["kits"]}["kit-alpha"]


def test_resolve_kits_points_at_the_served_major(catalog) -> None:
    """
    Ensure resolve_kits returns the SKILL.md URI of its major, no digests.
    """
    task = {"task": "test the alpha endpoint"}
    [payload] = _as(READER, _resolve(_modern(), task))
    entry = _as(READER, _get("skill://v2/kit-alpha/SKILL.md"))["skill"]

    assert _alpha(payload)["skill"] == entry["uri"]


def test_resolve_kits_skill_follows_the_pin(catalog) -> None:
    """
    Ensure a pin selects which major's skill URI resolve_kits returns.
    """
    task = {"task": "test the alpha endpoint", "pins": {"kit-alpha": "v1"}}
    [payload] = _as(READER, _resolve(_modern(), task))

    assert _alpha(payload)["skill"] == "skill://v1/kit-alpha/SKILL.md"


def test_skill_read_leaves_later_resolves_complete(catalog) -> None:
    """
    Ensure a skill read, which names no conversation, never makes a later
    resolve on the same MCP session leave a section out: the reader may be
    another agent.
    """
    task = {"task": "test the alpha endpoint"}
    [payload] = _as(
        READER,
        _resolve(
            Client(mcp, mode="legacy"),
            task,
            read="skill://v2/kit-alpha/SKILL.md",
        ),
    )

    assert (
        "Keep it layered (alpha two)."
        in (_alpha(payload)["always_load_markdown"])
    )


# ---------------------------------------------------------------------------
# search_kit_content
# ---------------------------------------------------------------------------


async def _search(query: str) -> dict[str, Any]:
    async with _modern() as client:
        result = await client.call_tool("search_kit_content", {"query": query})
    return result.data


def test_search_points_sections_at_the_files_that_carry_them(
    catalog,
) -> None:
    """
    Ensure an always-load hit points at SKILL.md, any other at its file,
    and that both URIs are readable.
    """
    [hit] = _as(READER, _search("layered pytest"))["results"]
    uris = {s["id"]: s["uri"] for s in hit["sections"]}
    assert (hit["skill"], uris) == (
        f"skill://{hit['version']}/kit-alpha/SKILL.md",
        {
            "invariant": f"skill://{hit['version']}/kit-alpha/SKILL.md",
            "testing": f"skill://{hit['version']}/kit-alpha/testing.md",
        },
    )
    assert "Use pytest" in _as(READER, _read(uris["testing"]))


# ---------------------------------------------------------------------------
# Selection telemetry: offers and fetches over a real connection
# ---------------------------------------------------------------------------


@pytest.fixture()
def metrics_store(tmp_path: Path) -> Iterator[local_store.LocalMetricsStore]:
    """Install a fresh local metrics store and offer memory."""
    local_store.reset_for_tests()
    selection_metrics.reset_for_tests()
    store = local_store.LocalMetricsStore(tmp_path / "m.db", retention_days=7)
    store.init()
    local_store._store = store
    yield store
    local_store.reset_for_tests()
    selection_metrics.reset_for_tests()


async def _resolve_then_fetch(client: Client, task: str) -> None:
    """Resolve *task*, then read kit-alpha's skill and call get_kit."""
    async with client:
        await client.call_tool("resolve_kits", {"task": task})
        await client.read_resource("skill://v1/kit-alpha/testing.md")
        await client.call_tool(
            "get_kit", {"name": "kit-alpha", "sections": ["testing"]}
        )


def test_session_fetches_link_to_the_resolve_offer(
    catalog, metrics_store
) -> None:
    """
    Ensure a session's skill read and get_kit count as fetches at rank 1.
    """
    _as(READER, _resolve_then_fetch(Client(mcp, mode="legacy"), "test alpha"))

    rows = metrics_store._conn.execute(
        "SELECT via, offered_rank FROM fetches ORDER BY id"
    ).fetchall()
    assert [(r["via"], r["offered_rank"]) for r in rows] == [
        ("resources/read", 1),
        ("get_kit", 1),
    ]
    [resolve] = metrics_store._conn.execute(
        "SELECT kits, response_tokens FROM resolve_events"
    ).fetchall()
    assert resolve["kits"] == 1
    assert resolve["response_tokens"] > 0


def test_sessionless_fetches_link_by_caller(catalog, metrics_store) -> None:
    """
    Ensure skills/get on the sessionless protocol links by the caller.
    """

    async def flow() -> None:
        async with _modern() as client:
            await client.call_tool("resolve_kits", {"task": "test alpha"})
            await client.get_skill_mcp("skill://v1/kit-alpha/SKILL.md")

    _as(READER, flow())

    [fetch] = metrics_store._conn.execute(
        "SELECT via, linked, offered_rank FROM fetches"
    ).fetchall()
    assert (fetch["via"], fetch["linked"], fetch["offered_rank"]) == (
        "skills/get",
        1,
        1,
    )


def test_no_task_text_is_persisted(catalog, metrics_store) -> None:
    """
    Ensure the metrics database never holds the task text.
    """
    task = "test the alpha endpoint with a secret phrase"
    _as(READER, _resolve_then_fetch(_modern(), task))
    metrics_store.close()

    raw = (metrics_store._path).read_bytes()
    wal = metrics_store._path.with_name(metrics_store._path.name + "-wal")
    if wal.exists():
        raw += wal.read_bytes()
    assert b"secret phrase" not in raw
