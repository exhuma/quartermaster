"""
A kit someone may not see does not exist for them, on any surface.

The same requests go to two servers: one with the catalog of a team the caller
is not in, one that has no such layer. Every answer must be the same, status,
headers and body, errors included. Requests name the hidden layer and its kits
wherever they can.

The surfaces are read from the running application: every REST route, MCP
tool, prompt, resource and skill, and the WebDAV tree. One that these tests do
not know how to call fails them, so a new one cannot be forgotten: say in
``PARAMETERS``, ``BODIES`` or ``TOOL_CALLS`` below how to ask it for a hidden
kit.
"""

from __future__ import annotations

import asyncio
import hashlib
import itertools
import json
import logging
import re
import shutil
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from fastmcp import Client
from fastmcp.skills.client import SkillsClientExtension

from app import retrieval_index, session_ledger
from app.config import get_settings
from app.main import create_app, mcp
from app.media_types import VENDOR_MEDIA_TYPE
from app.observability import local_store
from app.skills import catalog as skills_catalog
from app.storage import app_tokens
from tests.team_catalogs import (
    ADMIN,
    EDITOR,
    configure_layers,
    signed_in,
    write_kit,
)
from tests.word_embedder import WordEmbedder

MARK = "qzxhidden"
LAYER = f"{MARK}-team"
KIT = f"{MARK}-kit"
#: Held by the company-wide layer and, with other content, by the hidden one.
TWIN = "base-kit"

NO_TRANSIT = "Planning dinners for a private household."

MEMBER = (f"{MARK}-role", EDITOR)
OUTSIDERS = {
    "in no team": (),
    "admin and editor in no team": (ADMIN, EDITOR),
    "editor in another team": ("events-role", EDITOR),
}

KIT_NAMES = (KIT, TWIN, f"{MARK}-broken", "no-such-kit")

#: Values for path and query parameters, by name.
PARAMETERS: dict[str, tuple[str, ...]] = {
    "layer_id": (LAYER,),
    "team_id": (LAYER,),
    "address": (KIT, f"{LAYER}/{KIT}", TWIN),
    "kit": (KIT, TWIN),
    "name": KIT_NAMES,
    "version": ("v1",),
    "section_id": ("rules",),
    "from": ("v1",),
    "to": ("v2",),
    "window": ("30d",),
    "granularity": ("day",),
    "limit": ("50",),
    "q": (f"always {MARK}", KIT),
    "task": (f"always {MARK} when you prepare a base", f"use {LAYER}/{KIT}"),
    "client_id": (KIT,),
    "token_id": (KIT,),
    "job_id": ("{job_id}",),
    "path": (KIT,),
}

_SECTION = {"title": "Mine", "gloss": "Mine", "always_load": True}
_SECTIONS = [{"file": "rules.md", "body": "## Mine\n", **_SECTION}]
_NEW_KIT = {"name": KIT, "summary": "Mine", "sections": _SECTIONS}
_PROMPT = {"title": "Mine", "description": "Mine", "body": "Mine"}

#: A body for each route taking one, by method and the end of its path.
BODIES: dict[tuple[str, str], Any] = {
    ("POST", "/kits/layers/{layer_id}"): _NEW_KIT,
    ("POST", "/kits"): _NEW_KIT,
    ("POST", "/private-kits"): _NEW_KIT,
    ("PUT", "/applicability"): {"domains": [f"{MARK}-domain"]},
    ("POST", "/versions"): {
        "version": "v3",
        "summary": "Mine",
        "sections": _SECTIONS,
    },
    ("PUT", "/sections/{section_id}"): {"body": "## Mine\n", **_SECTION},
    ("POST", "/prompts/layers/{layer_id}"): {"name": KIT, **_PROMPT},
    ("POST", "/prompts"): {"name": KIT, **_PROMPT},
    ("POST", "/private-prompts"): {"name": KIT, **_PROMPT},
    ("PUT", "/prompts/layers/{layer_id}/{name}"): _PROMPT,
    ("PUT", "/prompts/{name}"): _PROMPT,
    ("PUT", "/private-prompts/{name}"): _PROMPT,
    ("POST", "/eval/resolution"): {"cases": "all"},
    ("PUT", "/subscriptions/{address:path}"): {"version": "v1"},
    ("POST", "/kit-suggestions"): {
        "task": f"always {MARK} when you prepare a base",
        "context": NO_TRANSIT,
    },
    ("POST", "/clients"): {"user_agent": KIT},
    ("POST", "/app-tokens"): {"label": KIT},
}

#: Figures over everybody's use of the server. They count what the hidden
#: team does, but must not name it.
TOTALS = ("/api/metrics/overview", "/metrics")

OTHER_ROUTES = (
    "/kits",
    "/dav",
    "/api/openapi.json",
    "/api/docs",
    "/docs/oauth2-redirect",
)

_ADDRESSES = (KIT, f"{LAYER}/{KIT}", f"{LAYER}/{TWIN}", TWIN, LAYER)
_TASKS = (f"always {MARK} when you prepare a base", f"use {LAYER}/{KIT}")

#: Arguments for each MCP tool.
TOOL_CALLS: dict[str, list[dict[str, Any]]] = {
    "resolve_kits": [
        {"task": task, "interactive": False, **extra}
        for task in _TASKS
        for extra in (
            {},
            {"include_diagnostics": True, "limit": 50},
            {"context": f"{MARK}-domain", "limit": 50},
            # Leaves out the kits of the transit domain, and counts them.
            {"context": NO_TRANSIT, "limit": 50},
            {"pins": {f"{LAYER}/{KIT}": "v1", KIT: "v9"}, "limit": 50},
        )
    ],
    "get_kit": [
        {"name": name, **extra}
        for name in _ADDRESSES
        for extra in (
            {},
            {"version": "v2"},
            {"pin": "v9"},
            {"sections": ["rules", "none"]},
        )
    ],
    "compare_kit_versions": [
        {"name": name, "from_version": "v1", "to_version": to}
        for name in _ADDRESSES
        for to in ("v2", "v9")
    ],
    "search_kit_content": [{"query": query, "limit": 50} for query in _TASKS],
    "evaluate_catalog": [{"cases": "all"}],
    "list_prompts": [{}],
    "get_prompt": [{"name": KIT}],
    "list_catalog_prompts": [{}],
    "get_catalog_prompt": [{"name": KIT}],
    "create_catalog_prompt": [{"name": KIT, "body": "Mine"}],
    "update_catalog_prompt": [{"name": KIT, "body": "Mine again"}],
    "delete_catalog_prompt": [{"name": KIT}],
}

_DAV_METHODS = (
    ("OPTIONS", {}),
    ("GET", {}),
    ("HEAD", {}),
    ("PROPFIND", {"Depth": "1"}),
    ("PROPFIND", {"Depth": "infinity"}),
    ("PROPPATCH", {}),
    ("LOCK", {}),
    ("UNLOCK", {"Lock-Token": "<x>"}),
    ("POST", {}),
    ("PUT", {}),
    ("MKCOL", {}),
    ("COPY", {"Destination": "/dav/company/copied"}),
    ("MOVE", {"Destination": "/dav/company/moved"}),
    ("DELETE", {}),
)

Answers = dict[str, str]


@dataclass
class Server:
    """One of the two servers, with what differs between any two of them
    taken out of its answers."""

    app: FastAPI
    client: TestClient
    root: Path
    provider: Any
    job_id: str = ""

    def text(self, value: Any) -> str:
        """Return *value* as comparable text."""
        text = value if isinstance(value, str) else json.dumps(value)
        text = text.replace(str(self.root), "<root>")
        text = re.sub(r"\d{4}-\d\d-\d\d[T ][\d:.]+(\+00:00|Z)?", "<time>", text)
        text = re.sub(r"\w{3}, \d\d \w{3} \d{4} [\d:]+ GMT", "<time>", text)
        text = re.sub(
            r'"(token|content-length)(\\?)": ?\\?"[^"]*"', r'"\1"', text
        )
        text = re.sub(r"(session_id\W+)[\w-]{22}(?![\w-])", r"\1<id>", text)
        # Figures that differ between any two moments.
        text = re.sub(
            r'(latency_ms|generated_at|quota-[\w-]+)([\\">: ]+)[\d.]+',
            r"\1\2",
            text,
        )
        return re.sub(
            r"\b[0-9a-f]{12,40}\b|\b[0-9a-f-]{36}\b|\b\d+-\d+-\d+\b",
            "<id>",
            text,
        )

    def rest(self, roles: tuple[str, ...], method: str, url: str) -> Any:
        """Send one REST request as a caller holding *roles*."""
        return self.client.request(
            method, url, headers=self.bearer(roles), json=_body(method, url)
        )

    def bearer(self, roles: tuple[str, ...]) -> dict[str, str]:
        sub = "-".join(["user", *roles])
        token = self.provider.keycloak_token(
            sub=sub, realm_access={"roles": list(roles)}
        )
        return {"Authorization": f"Bearer {token}"}


def _write_catalogs(layers: dict[str, Path]) -> None:
    write_kit(layers["company"], TWIN, "prepare a base", ("v1", "v2"))
    _tag(layers["company"] / TWIN, "transit")
    (layers["company"] / "catalog.toml").write_text(
        '[domains.transit]\ndescription = "Bus routes."\n'
    )
    write_kit(layers["events"], "events-kit", "plan an event")
    if LAYER not in layers:
        return
    hidden = layers[LAYER]
    write_kit(hidden, KIT, f"{MARK} a base", ("v1", "v2"))
    write_kit(hidden, TWIN, f"{MARK} differently", ("v1", "v2"))
    write_kit(hidden, f"{MARK}-broken", MARK)
    (hidden / f"{MARK}-broken/v1/instructions/index.toml").write_text(MARK)
    (hidden / "catalog.toml").write_text(
        f'mandatory = ["{KIT}"]\n{MARK}-key = 1\n\n'
        f'[subscribe]\n"{MARK}-nobody/{KIT}" = "v1"\n\n'
        f'[domains.{MARK}-domain]\ndescription = "{MARK} work"\n'
    )
    manifest = {"domains": [f"{MARK}-domain"], "always_select": True}
    for kit in (KIT, TWIN):
        (hidden / kit / "applicability.json").write_text(json.dumps(manifest))
        _tag(hidden / kit, f"{MARK}-domain", "transit")


def _tag(kit: Path, *domains: str) -> None:
    """Say that all majors of a kit are made for *domains*."""
    for index in kit.glob("*/instructions/index.toml"):
        index.write_text(f"domains = {list(domains)}\n{index.read_text()}")


def _forget() -> None:
    """Drop what the process remembers of an earlier server."""
    local_store.reset_for_tests()
    session_ledger.reset_for_tests()
    skills_catalog.clear_cache()
    retrieval_index.clear_caches()


@pytest.fixture()
def start(
    tmp_path: Path, provider: Any, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[[bool], Server]]:
    """Start a server with or without the hidden layer."""

    def _start(with_hidden: bool) -> Server:
        _forget()
        root = tmp_path / ("with" if with_hidden else "without")
        roles: dict[str, str | None] = {
            "company": None,
            "events": "events-role",
        }
        if with_hidden:
            roles = {"company": None, LAYER: MEMBER[0], "events": "events-role"}
        layers = configure_layers(
            monkeypatch,
            root,
            roles,
            OIDC_ISSUER=provider.keycloak,
            OIDC_AUDIENCE="quartermaster",
            PROMPTS_ROOT=str(root / "prompts"),
            PRIVATE_PROMPTS_ROOT=str(root / "private-prompts"),
            APP_TOKENS_PATH=str(root / "tokens.json"),
            CLIENT_REGISTRY_PATH=str(root / "clients.json"),
            METRICS_LOCAL_DB_PATH=str(root / "metrics.db"),
            METRICS_PROMETHEUS_ENABLED="true",
            METRICS_ALLOW_ANONYMOUS="true",
            SKILLS_LISTING="all",
            DAV_REQUIRE_TLS="false",
            WEBUI_DIST="/nonexistent",
            EMBEDDINGS_CACHE_DIR=str(root / "embeddings"),
        )
        WordEmbedder.install(monkeypatch)
        _write_catalogs(layers)
        app = create_app()
        client = TestClient(
            app,
            headers={"User-Agent": "Mozilla/5.0", "Accept": VENDOR_MEDIA_TYPE},
        )
        # mcp.http_app's lifespan cannot run twice, so only the store starts.
        local_store.init(get_settings())
        server = Server(app, client, root, provider)
        _be_busy(server)
        return server

    # Failed calls log a traceback each, which takes longer than the calls.
    logging.disable()
    yield _start
    logging.disable(logging.NOTSET)
    _forget()
    get_settings.cache_clear()


def _be_busy(server: Server) -> None:
    """Let a member use everything first, so caches and metrics are full."""
    with signed_in(*MEMBER, sub="the-member"):
        asyncio.run(_mcp_answers(server))
    job = server.rest(MEMBER, "POST", "/api/eval/resolution").json()
    server.job_id = job["job_id"]


# ---------------------------------------------------------------------------
# REST
# ---------------------------------------------------------------------------


def _body(method: str, url: str) -> Any:
    return next(
        (
            body
            for (known, path), body in _bodies_longest_first()
            if known == method and _matches(path, url)
        ),
        None,
    )


def _bodies_longest_first() -> list[tuple[tuple[str, str], Any]]:
    return sorted(BODIES.items(), key=lambda item: -len(item[0][1]))


def _matches(path: str, url: str) -> bool:
    escaped = re.escape(path)
    escaped = re.sub(r"\\\{\w+:path\\\}", ".+", escaped)
    pattern = re.sub(r"\\\{\w+\\\}", "[^/]+", escaped)
    return re.search(pattern + "$", url.partition("?")[0]) is not None


def _requests(app: FastAPI) -> list[tuple[str, str, str]]:
    """
    Return ``(method, route path, url)`` for every REST route, the ones that
    change something last.

    Fails for a route with a parameter or a body it does not know.
    """
    found: list[tuple[str, str, str]] = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            # The MCP and WebDAV apps are asked below; the rest serve
            # documentation.
            path = getattr(route, "path", "?")
            assert path in OTHER_ROUTES, f"say how to ask {path}"
            continue
        names = _parameters(route.dependant)
        unknown = set(names) - set(PARAMETERS)
        assert not unknown, f"{route.path}: add {unknown} to PARAMETERS"
        for method in route.methods - {"HEAD"}:
            for values in itertools.product(*(PARAMETERS[n] for n in names)):
                chosen = dict(zip(names, values, strict=True))
                url = _fill(route.path, chosen)
                if route.body_field is not None:
                    assert _body(method, url), f"add {route.path} to BODIES"
                found.append((method, route.path, url))
        # A team's kit in place of a bare name.
        if "{name}" in route.path and "{layer_id}" not in route.path:
            chosen["name"] = f"{LAYER}/{KIT}"
            found.append((method, route.path, _fill(route.path, chosen)))
    return sorted(found, key=lambda r: (r[0] != "GET", r[0] == "DELETE"))


def _parameters(dependant: Any) -> list[str]:
    """Return the names of the path and query parameters of a route, those
    its dependencies take included."""
    own = [f.alias for f in (*dependant.path_params, *dependant.query_params)]
    nested = [_parameters(d) for d in dependant.dependencies]
    return list(dict.fromkeys([*own, *itertools.chain(*nested)]))


def _fill(path: str, values: dict[str, str]) -> str:
    rest = dict(values)

    def take(match: re.Match[str]) -> str:
        return rest.pop(match.group(1).partition(":")[0])

    url = re.sub(r"\{([\w:]+)\}", take, path)
    query = "&".join(f"{k}={v}" for k, v in rest.items())
    return f"{url}?{query}" if query else url


def _rest_answers(server: Server, roles: tuple[str, ...]) -> Answers:
    """Return the answer to every REST request, by method and URL."""
    answers: Answers = {}
    for method, path, url in _requests(server.app):
        sent = url.replace("%7Bjob_id%7D", "{job_id}")
        sent = sent.replace("{job_id}", server.job_id)
        response = server.rest(roles, method, sent)
        if path == "/api/eval/resolution":
            response = _finished(server, roles, response.json()["job_id"])
        answers[f"{method} {url}"] = server.text(
            [response.status_code, dict(response.headers), response.text]
        )
    return answers


def _finished(server: Server, roles: tuple[str, ...], job_id: str) -> Any:
    """Wait for an evaluation and return the answer with its report."""
    for _ in range(200):
        response = server.rest(roles, "GET", f"/api/eval/resolution/{job_id}")
        if response.json()["status"] in ("completed", "failed"):
            return response
        time.sleep(0.05)
    raise AssertionError("the evaluation does not end")


# ---------------------------------------------------------------------------
# MCP
# ---------------------------------------------------------------------------


async def _attempt(call: Any) -> Any:
    """Return what *call* yields, or the error it raises."""
    try:
        return await call
    except Exception as exc:  # noqa: BLE001 - the error is the answer
        return f"{type(exc).__name__}: {exc}"


def _dump(value: Any) -> Any:
    if isinstance(value, list):
        return [_dump(item) for item in value]
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    return value if isinstance(value, str) else repr(value)


async def _mcp_answers(server: Server) -> Answers:
    """Return the answer of every MCP tool, prompt, resource and skill."""
    answers: Answers = {}
    async with Client(mcp, extensions=[SkillsClientExtension()]) as client:

        async def ask(what: str, call: Any) -> Any:
            result = await _attempt(call)
            answers[what] = server.text(_dump(result))
            return result

        await ask("server instructions", _constant(client.instructions))
        tools = await client.list_tools()
        await ask("list tools", _constant(tools))
        assert {t.name for t in tools} == set(TOOL_CALLS), "fix TOOL_CALLS"
        for name, calls in TOOL_CALLS.items():
            for arguments in calls:
                await ask(
                    f"{name} {json.dumps(arguments)}",
                    client.call_tool_mcp(name, arguments),
                )
        prompts = await ask("list prompts", client.list_prompts())
        for prompt in prompts:
            await ask(f"prompt {prompt.name}", client.get_prompt(prompt.name))
        listed = await ask("list resources", client.list_resources())
        templates = await ask("templates", client.list_resource_templates())
        assert not templates, "read the resource templates here too"
        await ask("list skills", client.list_skills_mcp())
        uris = {str(resource.uri) for resource in listed} | {
            f"skill://{version}/{address}/{file}"
            for address in _ADDRESSES
            for version in ("v1", "v9")
            for file in ("SKILL.md", "more.md", "_manifest", "none.md")
        }
        for uri in sorted(uris):
            await ask(f"read {uri}", client.read_resource(uri))
            await ask(f"skill {uri}", client.get_skill_mcp(uri))
    return answers


async def _constant(value: Any) -> Any:
    return value


# ---------------------------------------------------------------------------
# WebDAV
# ---------------------------------------------------------------------------


def _dav_requests() -> Iterator[tuple[str, str, dict[str, str]]]:
    places = (
        f"/dav/{LAYER}",
        f"/dav/{LAYER}/",
        f"/dav/{LAYER.upper()}/",
        f"/dav/{LAYER}/{KIT}/",
        f"/dav/{LAYER}/{KIT}/v1/instructions/rules.md",
        f"/dav/{LAYER}/catalog.toml",
        f"/dav/{LAYER}/none",
        f"/dav/company/%2e%2e/{LAYER}/{KIT}/",
    )
    yield "PROPFIND", "/dav", {"Depth": "1"}
    yield "PROPFIND", "/dav/", {"Depth": "infinity"}
    yield "PROPFIND", "/dav/company/", {"Depth": "infinity"}
    for (method, headers), place in itertools.product(_DAV_METHODS, places):
        yield method, place, headers
    for method, place in itertools.product(("COPY", "MOVE"), places):
        yield (
            method,
            f"/dav/company/{TWIN}/v1/instructions/more.md",
            {"Destination": f"http://testserver{place}"},
        )


def _dav_answers(server: Server, roles: tuple[str, ...]) -> Answers:
    _, token = app_tokens.mint(
        get_settings().app_tokens_path, "dav-user", roles=roles
    )
    answers: Answers = {}
    for method, url, headers in _dav_requests():
        response = server.client.request(
            method, url, headers=headers, auth=("any", token)
        )
        answers[f"{method} {url} {headers}"] = server.text(
            [response.status_code, dict(response.headers), response.text]
        )
    return answers


# ---------------------------------------------------------------------------
# The tests
# ---------------------------------------------------------------------------


def _everything(server: Server, roles: tuple[str, ...]) -> Answers:
    with signed_in(*roles, sub="the-outsider"):
        answers = asyncio.run(_mcp_answers(server))
    return {
        **answers,
        **_rest_answers(server, roles),
        **_dav_answers(server, roles),
    }


def _files(folder: Path) -> dict[str, str]:
    return {
        str(path.relative_to(folder)): hashlib.sha256(
            path.read_bytes()
        ).hexdigest()
        for path in folder.rglob("*")
        if path.is_file()
    }


@pytest.mark.parametrize("roles", OUTSIDERS.values(), ids=OUTSIDERS)
def test_a_hidden_layer_is_as_if_it_did_not_exist(
    start: Callable[[bool], Server], roles: tuple[str, ...]
) -> None:
    """Ensure every surface answers an outsider the same with and without
    the hidden layer, and that nothing they send changes it."""
    without = _everything(start(False), roles)
    server = start(True)
    before = _files(server.root / LAYER)
    answers = _everything(server, roles)

    assert answers.keys() == without.keys()
    totals = {k for k in answers if any(t in k for t in TOTALS)}
    assert totals
    different = {
        request: (answers[request], without[request])
        for request in answers.keys() - totals
        if answers[request] != without[request]
    }
    assert not different
    assert not [request for request in totals if MARK in answers[request]]
    left_out = [a for r, a in answers.items() if NO_TRANSIT in r]
    assert left_out
    assert all("left_out_by_context" in answer for answer in left_out)
    assert _files(server.root / LAYER) == before


def test_no_agent_hears_of_an_offer(start: Callable[[bool], Server]) -> None:
    """Ensure an offer nobody subscribed to changes no answer of MCP and
    WebDAV, and over REST only those people read offers from."""
    roles = ("events-role", EDITOR)

    def ask(server: Server) -> tuple[Answers, Answers]:
        with signed_in(*roles, sub="the-outsider"):
            agents = asyncio.run(_mcp_answers(server))
        reads = {
            url: server.text(server.rest(roles, method, url).text)
            for method, _, url in _requests(server.app)
            if method == "GET" and not any(t in url for t in TOTALS)
        }
        return {**agents, **_dav_answers(server, roles)}, reads

    without, reads_without = ask(start(False))
    server = start(True)
    rules = server.root / LAYER / "catalog.toml"
    rules.write_text(f"{rules.read_text()}\n[offer]\n{KIT} = 2026-12-01\n")
    agents, reads = ask(server)

    assert agents == without
    different = {url for url in reads if reads[url] != reads_without[url]}
    kit = f"/api/kits/layers/{LAYER}/{KIT}"
    assert {"/api/offers", kit} <= different
    assert not {
        url
        for url in different
        if url != "/api/offers"
        and not url.startswith((kit, "/api/kit-suggestions"))
        and f"{LAYER}/{KIT}" not in url
    }


def test_a_member_sees_the_kit_everywhere(
    start: Callable[[bool], Server],
) -> None:
    """Ensure the requests above do reach the hidden kit for its team."""
    server = start(True)
    with signed_in(*MEMBER, sub="another-member"):
        answers = asyncio.run(_mcp_answers(server))

    def unseen(asked: Answers, *about: str) -> set[str]:
        """The requests whose answer has nothing of the kit's own."""
        return {
            request
            for request, answer in asked.items()
            if all(part in request for part in about)
            and not re.search(f"{MARK} (a|differently|work)", answer)
        }

    team_kits = (f"{LAYER}/{KIT}", f"{LAYER}/{TWIN}")
    for address in team_kits:
        assert not unseen(answers, f'"name": "{address}", "', "v1")
        assert not unseen(answers, f'get_kit {{"name": "{address}"}}')
        assert not unseen(answers, f"read skill://v1/{address}/SKILL.md")
        assert not unseen(answers, f"read skill://v1/{address}/more.md")
        assert not unseen(answers, f"skill skill://v1/{address}/SKILL.md")
    assert all(NO_TRANSIT in r for r in unseen(answers, "resolve_kits"))
    assert not unseen(answers, "search_kit_content", "always")
    for listing in ("evaluate_catalog", "list resources", "list skills"):
        assert any(KIT in a for r, a in answers.items() if listing in r)

    # Its broken kit makes the listing of the layer itself fail.
    shutil.rmtree(server.root / LAYER / f"{MARK}-broken")
    reads = [
        url
        for method, path, url in _requests(server.app)
        if method == "GET"
        and path.startswith(("/api/kits/", "/api/search", "/api/kit-sugg"))
        and not re.search(
            f"/{MARK}-broken|no-such-kit|/{TWIN}|kits/{LAYER}/", url
        )
    ]
    assert len(reads) > 15
    for url in [*reads, "/api/kits", "/api/metrics/overview"]:
        response = server.rest(MEMBER, "GET", url)
        assert response.status_code == 200, url
        # The versions are the kit's, but do not name it.
        assert MARK in response.text or url.endswith("/versions"), url

    for url in (
        f"/api/teams/{LAYER}",
        f"/api/teams/{LAYER}/mandatory-candidates",
    ):
        response = server.rest(MEMBER, "GET", url)
        assert response.status_code == 200, url
    page = server.rest(MEMBER, "GET", f"/api/teams/{LAYER}").json()
    assert [e["address"] for e in page["agents_get"]["mandatory"]] == [KIT]
    assert [
        t["id"] for t in server.rest(MEMBER, "GET", "/api/teams").json()
    ] == [LAYER]

    _, token = app_tokens.mint(
        get_settings().app_tokens_path, "member", roles=MEMBER
    )
    for method, url in (
        ("PROPFIND", f"/dav/{LAYER}/"),
        ("GET", f"/dav/{LAYER}/{KIT}/v1/instructions/rules.md"),
    ):
        response = server.client.request(method, url, auth=("any", token))
        assert response.status_code < 300
        assert MARK in response.text
