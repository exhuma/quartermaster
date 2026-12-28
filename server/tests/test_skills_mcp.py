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

from app import resolver, selection_metrics, session_ledger
from app.main import mcp
from app.observability import local_store
from app.private_kits import private_root_for
from app.skills import catalog as skills_catalog
from tests.callers import reset_identity, set_identity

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
def catalog(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[SimpleNamespace]:
    """A public kit with two majors and a private kit owned by alice."""
    public = tmp_path / "kits"
    private = tmp_path / "private"
    _write_major(public, "kit-alpha", "v1", "alpha one")
    _write_major(public, "kit-alpha", "v2", "alpha two")
    kit_settings = SimpleNamespace(kits_root=public, private_kits_root=private)
    monkeypatch.setattr("app.kits.get_settings", lambda: kit_settings)
    monkeypatch.setattr("app.private_kits.get_settings", lambda: kit_settings)
    _write_major(private_root_for("alice-sub"), "alice-kit", "v1", "secret")

    qm = SimpleNamespace(skills_listing="none", resolve_dedup_enabled=True)
    monkeypatch.setattr("app.skills.provider.get_settings", lambda: qm)
    monkeypatch.setattr(resolver, "_settings_or_none", lambda: None)
    skills_catalog.clear_cache()
    session_ledger.reset_for_tests()
    yield SimpleNamespace(public=public, settings=qm)
    skills_catalog.clear_cache()
    session_ledger.reset_for_tests()


def _modern() -> Client:
    return Client(mcp, extensions=[SkillsClientExtension()])


def _as(sub: str | None, coro: Any) -> Any:
    """Run *coro* with *sub* as the connected caller."""
    tokens = set_identity(sub, sub)
    try:
        return asyncio.run(coro)
    finally:
        reset_identity(tokens)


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
    result = _as(None, _get("skill://v2/kit-alpha/SKILL.md"))

    assert [r["uri"] for r in result["skill"]["resources"]] == [
        "skill://v2/kit-alpha/SKILL.md",
        "skill://v2/kit-alpha/testing.md",
    ]


def test_get_frontmatter_names_kit_major_and_tools(catalog) -> None:
    """
    Ensure the entry's frontmatter carries kit name, summary and metadata.
    """
    result = _as(None, _get("skill://v1/kit-alpha/SKILL.md"))

    assert result["skill"]["frontmatter"] == {
        "name": "kit-alpha",
        "description": "kit-alpha v1.",
        "metadata": {"version": "v1", "requires-tools": "mail.send"},
    }


def test_digests_and_sizes_match_the_served_bytes(catalog) -> None:
    """
    Ensure every advertised digest and size describes what a read returns.
    """
    entry = _as(None, _get("skill://v2/kit-alpha/SKILL.md"))["skill"]
    uris = [r["uri"] for r in entry["resources"]]
    served = _as(None, _read_all(uris))

    assert {r["uri"]: (r["digest"], r["size"]) for r in entry["resources"]} == {
        uri: ("sha256:" + hashlib.sha256(data).hexdigest(), len(data))
        for uri, data in served.items()
    }


def test_section_file_matches_get_kit_text(catalog) -> None:
    """
    Ensure a section file is the text get_kit returns for that section.
    """
    text = _as(None, _read("skill://v2/kit-alpha/testing.md"))

    assert text == "## Testing\n\nUse pytest (alpha two).\n"


def test_skill_md_inlines_always_load_and_links_the_rest(catalog) -> None:
    """
    Ensure SKILL.md carries the always-load text and links other sections.
    """
    text = _as(None, _read("skill://v1/kit-alpha/SKILL.md"))

    assert "Keep it layered (alpha one)." in text
    assert "- [Testing](testing.md): How to test." in text


def test_unknown_skill_is_invalid_params(catalog) -> None:
    """
    Ensure skills/get on an unknown skill fails with -32602.
    """
    with pytest.raises(MCPError) as excinfo:
        _as(None, _get("skill://v9/kit-alpha/SKILL.md"))

    assert excinfo.value.error.code == -32602


def test_kit_with_invalid_manifest_is_not_a_skill(catalog) -> None:
    """
    Ensure a kit left out of selection for a bad manifest is not served.
    """
    (catalog.public / "kit-alpha" / "applicability.json").write_text(
        '{"requires_tools": "yes"}', encoding="utf-8"
    )

    with pytest.raises(MCPError) as excinfo:
        _as(None, _get("skill://v2/kit-alpha/SKILL.md"))

    assert excinfo.value.error.code == -32602


def test_get_on_a_section_uri_is_invalid_params(catalog) -> None:
    """
    Ensure skills/get only accepts a skill's SKILL.md URI.
    """
    with pytest.raises(MCPError) as excinfo:
        _as(None, _get("skill://v2/kit-alpha/testing.md"))

    assert excinfo.value.error.code == -32602


def test_resource_read_works_on_the_handshake_era(catalog) -> None:
    """
    Ensure clients without the Skills extension can still read the files.
    """
    text = _as(
        None,
        _read("skill://v2/kit-alpha/testing.md", Client(mcp, mode="legacy")),
    )

    assert "alpha two" in text


def test_runtime_edit_is_served_without_restart(catalog) -> None:
    """
    Ensure a section written after a read is served on the next request.
    """
    uri = "skill://v2/kit-alpha/testing.md"
    _as(None, _read(uri))
    section = catalog.public / "kit-alpha" / "v2" / "instructions"
    (section / "testing.md").write_text("## Testing\n\nEdited.\n")

    assert _as(None, _read(uri)) == "## Testing\n\nEdited.\n"


def test_unchanged_kit_is_generated_once(catalog, monkeypatch) -> None:
    """
    Ensure repeated requests reuse the generated skill while files are
    unchanged.
    """
    calls: list[tuple[str, str]] = []
    real_build = skills_catalog.build_kit_skill

    def _counting(name: str, version: str, subject: str | None) -> Any:
        calls.append((name, version))
        return real_build(name, version, subject)

    monkeypatch.setattr(skills_catalog, "build_kit_skill", _counting)
    for _ in range(3):
        _as(None, _get("skill://v2/kit-alpha/SKILL.md"))

    assert calls == [("kit-alpha", "v2")]


# ---------------------------------------------------------------------------
# Private kits
# ---------------------------------------------------------------------------


def test_owner_gets_their_private_kit(catalog) -> None:
    """
    Ensure a private kit is a skill for its owner.
    """
    result = _as("alice-sub", _get("skill://v1/alice-kit/SKILL.md"))

    assert result["skill"]["frontmatter"]["name"] == "alice-kit"


@pytest.mark.parametrize("caller", ["bob-sub", None])
def test_others_cannot_get_a_private_kit(catalog, caller) -> None:
    """
    Ensure a private kit is an unknown skill for anyone but its owner.
    """
    with pytest.raises(MCPError) as excinfo:
        _as(caller, _get("skill://v1/alice-kit/SKILL.md"))

    assert excinfo.value.error.code == -32602


def test_others_cannot_read_a_private_kit_file(catalog) -> None:
    """
    Ensure a private kit's files cannot be read by another caller.
    """
    with pytest.raises(MCPError, match="Resource not found"):
        _as("bob-sub", _read("skill://v1/alice-kit/SKILL.md"))


# ---------------------------------------------------------------------------
# Listing
# ---------------------------------------------------------------------------


def test_listing_names_only_the_guide_by_default(catalog) -> None:
    """
    Ensure skills/list advertises the guide on using the server, and no kit
    unless the deployment opts in.
    """
    assert [s["uri"] for s in _as(None, _list())["skills"]] == [GUIDE_URI]


def test_unlisted_skill_stays_gettable(catalog) -> None:
    """
    Ensure skills/get serves a skill that skills/list does not advertise.
    """
    result = _as(None, _get("skill://v1/kit-alpha/SKILL.md"))

    assert result["skill"]["uri"] == "skill://v1/kit-alpha/SKILL.md"


def test_listing_all_lists_every_visible_major(catalog) -> None:
    """
    Ensure QM_SKILLS_LISTING=all lists each kit major the caller can see.
    """
    catalog.settings.skills_listing = "all"

    uris = [s["uri"] for s in _as("alice-sub", _list())["skills"]]

    assert uris == [
        GUIDE_URI,
        "skill://v1/alice-kit/SKILL.md",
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

    listed = {str(r.uri): r for r in _as(None, go())}
    skill_md = listed["skill://v2/kit-alpha/SKILL.md"]

    assert (skill_md.name, skill_md.description) == (
        "kit-alpha",
        "kit-alpha v2.",
    )


def test_listing_all_hides_other_owners_private_kits(catalog) -> None:
    """
    Ensure a listing never shows another caller's private kit.
    """
    catalog.settings.skills_listing = "all"

    uris = [s["uri"] for s in _as("bob-sub", _list())["skills"]]

    assert "skill://v1/alice-kit/SKILL.md" not in uris


# ---------------------------------------------------------------------------
# Scripts and other files
# ---------------------------------------------------------------------------

_SCRIPT = "skill://v2/kit-alpha/scripts/check.py"


def _write_file(major: Path, path: str, data: bytes) -> None:
    (major / path).parent.mkdir(exist_ok=True)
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
    _write_file(catalog.public / "kit-alpha/v2", "scripts/check.py", b"x = 1\n")

    [content] = _as(None, _contents(_SCRIPT))

    assert base64.b64decode(content.blob) == b"x = 1\n"


def test_skill_lists_its_files(catalog) -> None:
    """
    Ensure SKILL.md links a script and skills/get lists it with its digest.
    """
    data = b"x = 1\n"
    _write_file(catalog.public / "kit-alpha/v2", "scripts/check.py", data)
    uri = "skill://v2/kit-alpha/SKILL.md"

    listed = {
        r["uri"]: r["digest"]
        for r in _as(None, _get(uri))["skill"]["resources"]
    }

    assert listed[_SCRIPT] == f"sha256:{hashlib.sha256(data).hexdigest()}"
    assert "[scripts/check.py](scripts/check.py)" in _as(None, _read(uri))


def test_changed_script_is_served_without_restart(catalog) -> None:
    """
    Ensure a script replaced at runtime is served on the next read.
    """
    major = catalog.public / "kit-alpha/v2"
    _write_file(major, "scripts/check.py", b"old")
    _as(None, _contents(_SCRIPT))
    _write_file(major, "scripts/check.py", b"newer")

    [content] = _as(None, _contents(_SCRIPT))

    assert base64.b64decode(content.blob) == b"newer"


def test_unservable_files_are_unknown(catalog, tmp_path) -> None:
    """
    Ensure a link out of the catalog, a hidden file and Markdown in a file
    folder are unknown resources, and that the kit is still served.
    """
    major = catalog.public / "kit-alpha/v2"
    for name in (".DS_Store", "notes.md"):
        _write_file(major, f"scripts/{name}", b"x")
    (tmp_path / "secret").write_text("secret")
    (major / "scripts/link.py").symlink_to(tmp_path / "secret")

    for name in (".DS_Store", "notes.md", "link.py"):
        with pytest.raises(Exception, match="(?i)unknown|not found"):
            _as(None, _contents(f"skill://v2/kit-alpha/scripts/{name}"))
    assert "Invariants" in _as(None, _read("skill://v2/kit-alpha/SKILL.md"))


def test_others_cannot_read_a_private_script(catalog) -> None:
    """
    Ensure only the owner of a private kit reads its script, by resource and
    by get_kit.
    """
    major = private_root_for("alice-sub") / "alice-kit/v1"
    _write_file(major, "scripts/check.py", b"mine")
    uri = "skill://v1/alice-kit/scripts/check.py"

    [content] = _as("alice-sub", _contents(uri))
    assert base64.b64decode(content.blob) == b"mine"
    with pytest.raises(Exception, match="(?i)unknown|not found"):
        _as("bob-sub", _contents(uri))
    with pytest.raises(Exception, match="alice-kit"):
        _as("bob-sub", _kit_file("alice-kit", "scripts/check.py"))


def test_get_kit_returns_a_file_as_text(catalog) -> None:
    """
    Ensure a client without resources gets a script's text from get_kit, and
    an unknown file fails with the names of the files there are.
    """
    _write_file(catalog.public / "kit-alpha/v2", "scripts/check.py", b"x = 1\n")

    assert _as(None, _kit_file("kit-alpha", "scripts/check.py")) == "x = 1\n"
    with pytest.raises(Exception, match="scripts/check.py"):
        _as(None, _kit_file("kit-alpha", "../CHANGELOG.md"))


# ---------------------------------------------------------------------------
# Wire shape
# ---------------------------------------------------------------------------


def test_list_result_matches_the_extension_schema(catalog) -> None:
    """
    Ensure a non-empty skills/list result validates against the schema.
    """
    catalog.settings.skills_listing = "all"
    result = _as("alice-sub", _list())

    _schema_validator("ListSkillsResult").validate(result)


def test_get_result_matches_the_extension_schema(catalog) -> None:
    """
    Ensure a skills/get result validates against the schema.
    """
    result = _as(None, _get("skill://v2/kit-alpha/SKILL.md"))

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
    [payload] = _as(None, _resolve(_modern(), task))
    entry = _as(None, _get("skill://v2/kit-alpha/SKILL.md"))["skill"]

    assert _alpha(payload)["skill"] == entry["uri"]


def test_resolve_kits_skill_follows_the_pin(catalog) -> None:
    """
    Ensure a pin selects which major's skill URI resolve_kits returns.
    """
    task = {"task": "test the alpha endpoint", "pins": {"kit-alpha": "v1"}}
    [payload] = _as(None, _resolve(_modern(), task))

    assert _alpha(payload)["skill"] == "skill://v1/kit-alpha/SKILL.md"


def test_skill_read_leaves_later_resolves_complete(catalog) -> None:
    """
    Ensure a skill read, which names no conversation, never makes a later
    resolve on the same MCP session leave a section out: the reader may be
    another agent.
    """
    task = {"task": "test the alpha endpoint"}
    [payload] = _as(
        None,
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
    [hit] = _as(None, _search("layered pytest"))["results"]
    uris = {s["id"]: s["uri"] for s in hit["sections"]}
    assert (hit["skill"], uris) == (
        f"skill://{hit['version']}/kit-alpha/SKILL.md",
        {
            "invariant": f"skill://{hit['version']}/kit-alpha/SKILL.md",
            "testing": f"skill://{hit['version']}/kit-alpha/testing.md",
        },
    )
    assert "Use pytest" in _as(None, _read(uris["testing"]))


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
    _as(None, _resolve_then_fetch(Client(mcp, mode="legacy"), "test alpha"))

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

    _as("bob-sub", flow())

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
    _as("carol-sub", _resolve_then_fetch(_modern(), task))
    metrics_store.close()

    raw = (metrics_store._path).read_bytes()
    wal = metrics_store._path.with_name(metrics_store._path.name + "-wal")
    if wal.exists():
        raw += wal.read_bytes()
    assert b"secret phrase" not in raw
