"""
A kit someone may not see does not exist for them, on any surface.

The same requests go to two servers: one with a space the caller is not in, one
that has no such space. Every answer must be the same, status, headers and
body, errors included. Requests name the hidden space and its kits wherever
they can.

The same holds for what is left of a space when another one takes a single kit
from it. An offer nobody took is hidden from agents only: people may find it.

The surfaces are read from the running application: every REST route, MCP
tool, prompt, resource and skill. One that these tests do not know how to call
fails them, so a new one cannot be forgotten: say in
``PARAMETERS``, ``BODIES`` or ``TOOL_CALLS`` below how to ask it for a hidden
kit.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import logging
import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute, iter_route_contexts
from fastapi.testclient import TestClient
from fastmcp import Client
from fastmcp.skills.client import SkillsClientExtension

from app import retrieval_index, session_ledger
from app.config import get_settings
from app.database import prepare_database
from app.main import create_app, mcp
from app.media_types import VENDOR_MEDIA_TYPE
from app.observability import local_store
from tests.callers import ADMIN
from tests.catalogs import Spaces, signed_in, write_kit, write_prompt
from tests.word_embedder import WordEmbedder

MARK = "qzxhidden"
OTHER = f"{MARK}-other"
SPACE = f"{MARK}-space"
KIT = f"{MARK}-kit"
#: In a space everybody here reads and, with other content, in the hidden one.
TWIN = "base-kit"

NO_ID = "00000000-0000-0000-0000-000000000000"
NO_TRANSIT = "Planning dinners for a private household."

#: The roles of an outsider, and the spaces they read.
OUTSIDERS = {
    "in other spaces": ((), ("company", "events")),
    "admin in another space": ((ADMIN,), ("company",)),
}

KIT_NAMES = (KIT, TWIN, f"{MARK}-broken", "no-such-kit")

#: Values for path and query parameters, by name.
PARAMETERS: dict[str, tuple[str, ...]] = {
    "name": KIT_NAMES,
    "version": ("v1",),
    "section_id": ("rules",),
    "from": ("v1",),
    "to": ("v2",),
    "window": ("30d",),
    "granularity": ("day",),
    "limit": ("50",),
    "q": (f"always {MARK}", KIT),
    "task": (f"always {MARK} when you prepare a base", f"use {SPACE}/{KIT}"),
    "client_id": (KIT,),
    "job_id": ("{job_id}",),
    "path": (KIT,),
    "space": (SPACE, "company", "no-such-space"),
    "user_id": (KIT,),
    "role": (f"{MARK}-role",),
    "invitation_id": (NO_ID,),
    "source_id": (NO_ID,),
    "runner_id": (NO_ID,),
    # Not the hidden space: a person may subscribe to what it offers.
    "provider": ("company", "no-such-space"),
    "offered": ("false",),
}

#: A body for each route taking one, by method and the end of its path.
BODIES: dict[tuple[str, str], Any] = {
    ("POST", "/eval/resolution"): {"cases": "all"},
    ("POST", "/kit-suggestions"): {
        "task": f"always {MARK} when you prepare a base",
        "context": NO_TRANSIT,
    },
    ("POST", "/clients"): {"user_agent": KIT},
    # No valid name, or it would show that the name is taken.
    ("POST", "/spaces"): {"slug": f"-{SPACE}", "name": SPACE},
    ("PUT", "/spaces/{space}"): {
        "name": SPACE,
        "description": "",
        "accepts_shared_runners": True,
    },
    ("PUT", "/members/{user_id}"): {"permissions": ["read"]},
    ("PUT", "/roles"): {"permissions": ["read"]},
    ("POST", "/invitations"): {"permissions": ["read"]},
    ("POST", "/invitation-previews"): {"token": KIT},
    ("POST", "/memberships"): {"token": KIT},
    ("PUT", "/manager"): {"user_id": KIT},
    ("POST", "/sources"): {
        "name": SPACE,
        "adapter": "folder",
        "settings": {"folder": KIT},
    },
    ("PUT", "/sources/{source_id}"): {
        "name": SPACE,
        "settings": {"folder": KIT},
    },
    ("PUT", "/source-order"): {"order": []},
    ("PUT", "/subscriptions/{provider}"): {
        "everything": False,
        "kits": {KIT: "v1"},
    },
    ("POST", "/runners"): {"name": SPACE},
    ("POST", "/shared-runners"): {"name": ""},
}

#: Figures over everybody's use of the server. They count what the members of
#: the hidden space do, but must not name it.
TOTALS = (
    "/api/metrics/overview",
    "/metrics",
    f"/api/kits/{TWIN}/version-adoption?space=company",
)

#: The same for a kit that somebody subscribed to.
TOTALS_OF_KIT = (
    f"/api/kits/{KIT}/version-adoption",
    f"/api/kits/{SPACE}/{KIT}/version-adoption",
)

#: What people see of every offer, before anybody took it.
FOR_PEOPLE = ("GET /api/offers", "offered=true")

OTHER_ROUTES = (
    "/kits",
    "/api/runner",  # for programs with tokens of their own
    "/api/openapi.json",
    "/api/docs",
    "/docs/oauth2-redirect",
)

_ADDRESSES = (KIT, f"{SPACE}/{KIT}", f"{SPACE}/{TWIN}", TWIN, SPACE)
_TASKS = (f"always {MARK} when you prepare a base", f"use {SPACE}/{KIT}")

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
            {"pins": {f"{SPACE}/{KIT}": "v1", KIT: "v9"}, "limit": 50},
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
    "get_catalog_prompt": [{"name": name} for name in _ADDRESSES],
}

Answers = dict[str, str]


@dataclass
class Server:
    """One of the two servers, with what differs between any two of them
    taken out of its answers."""

    app: FastAPI
    client: TestClient
    root: Path
    provider: Any
    spaces: Spaces
    job_id: str = ""
    people: dict[tuple[str, ...], dict[str, str]] = field(default_factory=dict)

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

    def rest(self, name: str, method: str, url: str) -> Any:
        """Send one REST request as somebody of :meth:`sign_in`."""
        headers = self.people[name]
        body = _body(method, url)
        return self.client.request(method, url, headers=headers, json=body)

    def sign_in(
        self, name: str, roles: tuple[str, ...], spaces: tuple[str, ...]
    ) -> None:
        """Let *name* read these spaces, in the browser and through MCP."""
        self.people[name] = self.provider.person(
            self.client, sub=name, realm_access={"roles": list(roles)}
        )
        token = self.provider.keycloak_token(
            sub=name, realm_access={"roles": list(roles)}
        )
        self.people[f"agent of {name}"] = {"Authorization": f"Bearer {token}"}
        user_id = self.rest(name, "GET", "/api/me").json()["sub"]
        for user in (name, user_id):
            for space in spaces:
                self.spaces.let(user, space, "read", "manage")


def _write_spaces(spaces: Spaces, with_hidden: bool, taken: bool) -> None:
    company = spaces.folder("company")
    write_kit(
        company, TWIN, "prepare a base", ("v1", "v2"), domains=["transit"]
    )
    write_prompt(company, TWIN, "Prepare a base.")
    (company / "catalog.toml").write_text(
        '[domains.transit]\ndescription = "Bus routes."\n'
    )
    write_kit(spaces.folder("events"), "events-kit", "plan an event")
    spaces.sync("company")
    spaces.sync("events")
    hidden = spaces.folder(SPACE)
    tags = [f"{MARK}-domain", "transit"]
    rules = (
        f'mandatory = ["{KIT}"]\n{MARK}-key = 1\n\n'
        f'[domains.{MARK}-domain]\ndescription = "{MARK} work"\n'
        f'[domains.transit]\ndescription = "{MARK} work"\n'
    )
    if with_hidden or taken:
        write_kit(hidden, KIT, f"{MARK} a base", ("v1", "v2"), domains=tags)
        (hidden / "catalog.toml").write_text(
            f"{rules}[offer]\n{KIT} = 2026-12-01\n"
            if taken
            else f'offer = "all"\n{rules}'
        )
        spaces.sync(SPACE)
    if taken:
        spaces.subscribe("company", SPACE, {KIT: "v1"})
    if not with_hidden:
        return
    write_kit(hidden, TWIN, f"{MARK} differently", ("v1", "v2"), domains=tags)
    broken = write_kit(hidden, f"{MARK}-broken", MARK)
    (broken / "v1/instructions/index.toml").write_text(MARK)
    write_prompt(hidden, KIT, f"{MARK} differently")
    write_prompt(hidden, TWIN, f"{MARK} differently")
    if taken:
        (hidden / "more").mkdir()
        (hidden / "more" / "catalog.toml").write_text(
            f'mandatory = ["{TWIN}"]\n[offer]\n{TWIN} = 2026-12-01\n'
            f'[domains.{OTHER}]\ndescription = "{NO_TRANSIT}"\n'
        )
        changes = (hidden / KIT / "CHANGELOG.md").read_text()
        write_kit(hidden, KIT, f"{MARK} a base", ("v3",), domains=[OTHER])
        # The one file of a kit that is about all its majors.
        (hidden / KIT / "CHANGELOG.md").write_text(changes)
        (hidden / "eval-cases.yaml").write_text(
            f"cases:\n- task: {MARK} case\n  kits_include: [{TWIN}]\n"
        )
    assert spaces.sync(SPACE)


def _forget() -> None:
    """Drop what the process remembers of an earlier server."""
    local_store.reset_for_tests()
    session_ledger.reset_for_tests()
    retrieval_index.clear_caches()


@pytest.fixture()
def start(
    tmp_path: Path, provider: Any, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Callable[..., Server]]:
    """Start a server with or without the hidden space. When the space
    ``company`` has *taken* its kit, without means without all the rest."""

    def _start(with_hidden: bool, taken: bool = False) -> Server:
        _forget()
        root = tmp_path / ("with" if with_hidden else "without")
        for name, value in {
            "OIDC_ISSUER": provider.keycloak,
            "OIDC_AUDIENCE": "quartermaster",
            "DATABASE_PATH": str(root / "quartermaster.db"),
            "CLIENT_REGISTRY_PATH": str(root / "clients.json"),
            "METRICS_LOCAL_DB_PATH": str(root / "metrics.db"),
            "METRICS_PROMETHEUS_ENABLED": "true",
            "METRICS_ALLOW_ANONYMOUS": "true",
            "SKILLS_LISTING": "all",
            "WEBUI_DIST": "/nonexistent",
            "EMBEDDINGS_CACHE_DIR": str(root / "embeddings"),
        }.items():
            monkeypatch.setenv(f"QM_{name}", value)
        get_settings.cache_clear()
        prepare_database(root / "quartermaster.db")
        WordEmbedder.install(monkeypatch)
        spaces = Spaces(root / "sources")
        _write_spaces(spaces, with_hidden, taken)
        app = create_app()
        client = TestClient(
            app,
            headers={"User-Agent": "Mozilla/5.0", "Accept": VENDOR_MEDIA_TYPE},
        )
        # mcp.http_app's lifespan cannot run twice, so only the store starts.
        local_store.init(get_settings())
        server = Server(app, client, root, provider, spaces)
        _be_busy(server, (SPACE,) if with_hidden else ())
        return server

    # Failed calls log a traceback each, which takes longer than the calls.
    logging.disable()
    yield _start
    logging.disable(logging.NOTSET)
    _forget()
    get_settings.cache_clear()


def _be_busy(server: Server, spaces: tuple[str, ...]) -> None:
    """Let a member use everything first, so caches and metrics are full."""
    server.sign_in("member", (), ("company", *spaces))
    with signed_in("member"):
        asyncio.run(_mcp_answers(server))
    job = server.rest("member", "POST", "/api/eval/resolution").json()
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
    for route in iter_route_contexts(app.routes):
        if not isinstance(route.original_route, APIRoute):
            # The MCP app is asked below; the rest serve documentation.
            path = getattr(route, "path", "?")
            assert path in OTHER_ROUTES, f"say how to ask {path}"
            continue
        if route.path.startswith("/auth/"):
            continue  # The sign-in knows nothing of kits.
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
        # An address in place of a bare name.
        if "{name}" in route.path:
            chosen["name"] = f"{SPACE}/{KIT}"
            found.append((method, route.path, _fill(route.path, chosen)))
        if "offered" in names:
            asked = {"name": KIT, "space": SPACE, "offered": "true"}
            found.append(("GET", route.path, _fill(route.path, chosen | asked)))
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


def _rest_answers(server: Server, name: str) -> Answers:
    """Return the answer to every REST request, by method and URL. An agent
    asks only what people get another answer to, the rest is the same code."""
    answers: Answers = {}
    for method, path, url in _requests(server.app):
        if name.startswith("agent") and not any(
            part in f"{method} {url}"
            for part in (*FOR_PEOPLE, "/subscri", "GET /api/spaces")
        ):
            continue
        sent = url.replace("%7Bjob_id%7D", "{job_id}")
        sent = sent.replace("{job_id}", server.job_id)
        response = server.rest(name, method, sent)
        if path == "/api/eval/resolution":
            response = _finished(server, name, response.json()["job_id"])
        body = server.text(response.text)
        if path.endswith("/members") and response.is_success:
            # They come in the order of their random ids.
            body = str(sorted(str(member) for member in json.loads(body)))
        answers[f"{method} {url}"] = server.text(
            [response.status_code, dict(response.headers), body]
        )
    return answers


def _finished(server: Server, name: str, job_id: str) -> Any:
    """Wait for an evaluation and return the answer with its report."""
    for _ in range(200):
        response = server.rest(name, "GET", f"/api/eval/resolution/{job_id}")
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
# The tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("roles", "spaces"), OUTSIDERS.values(), ids=OUTSIDERS)
def test_a_hidden_space_is_as_if_it_did_not_exist(
    start: Callable[..., Server],
    roles: tuple[str, ...],
    spaces: tuple[str, ...],
) -> None:
    """Ensure every surface answers an outsider the same with and without
    the hidden space, although it offers all its kits; only people see the
    offers."""
    without = _outsider_answers(start(False), roles, spaces)
    answers = _outsider_answers(start(True), roles, spaces)

    people = {r for r in answers if any(part in r for part in FOR_PEOPLE)}
    assert all(
        without[r] == answers[r] for r in people if r.startswith("agent")
    )
    assert any(MARK in answers[r] for r in people)
    _assert_same(answers, without, ignored=people)
    totals = {k for k in answers if any(t in k for t in TOTALS)}
    assert not [request for request in totals if MARK in answers[request]]
    left_out = [a for r, a in answers.items() if NO_TRANSIT in r]
    assert left_out
    assert all("left_out_by_context" in answer for answer in left_out)


def test_a_subscription_shows_nothing_else_of_the_space(
    start: Callable[..., Server],
) -> None:
    """Ensure a subscriber of one kit, held at a major, gets the same answers
    whatever else its space has: other kits, also offered, mandatory or broken
    ones, newer majors, prompts, domains and evaluation cases."""
    spaces = OUTSIDERS["in other spaces"][1]
    without = _outsider_answers(start(False, taken=True), (), spaces)
    answers = _outsider_answers(start(True, taken=True), (), spaces)

    people = {
        r
        for r in answers
        if not r.startswith("agent")
        and any(part in r for part in (*FOR_PEOPLE, "/subscriptions"))
    }
    used = {r for r in answers if any(t in r for t in TOTALS_OF_KIT)}
    assert not [r for r in used if re.search(r'v[23]\\*"', answers[r])]
    assert any('"counts' in answers[r] for r in used)
    _assert_same(answers, without, ignored=people | used)
    assert MARK in answers[f'get_kit {{"name": "{KIT}"}}']
    secret = re.compile(f"{SPACE}/{TWIN}|{MARK}-broken|{OTHER}|differently")
    totals = {k for k in answers if any(t in k for t in TOTALS)}
    assert not [r for r in totals if secret.search(answers[r])]


def _outsider_answers(
    server: Server, roles: tuple[str, ...], spaces: tuple[str, ...]
) -> Answers:
    """Return what an outsider and their agent get from every surface."""
    server.sign_in("outsider", roles, spaces)
    with signed_in("outsider", *roles):
        answers = asyncio.run(_mcp_answers(server))
    for request, answer in _rest_answers(server, "agent of outsider").items():
        answers[f"agent {request}"] = answer
    return {**answers, **_rest_answers(server, "outsider")}


def _assert_same(answers: Answers, without: Answers, ignored: set[str]) -> None:
    assert answers.keys() == without.keys()
    totals = {k for k in answers if any(t in k for t in TOTALS)}
    assert totals
    different = {
        request: (answers[request], without[request])
        for request in answers.keys() - totals - ignored
        if answers[request] != without[request]
    }
    assert not different


def test_a_member_sees_the_kit_everywhere(
    start: Callable[..., Server],
) -> None:
    """Ensure the requests above do reach the hidden kits for a member."""
    server = start(True)
    with signed_in("member"):
        answers = asyncio.run(_mcp_answers(server))

    def unseen(asked: Answers, *about: str) -> set[str]:
        """The requests whose answer has nothing of the kit's own."""
        return {
            request
            for request, answer in asked.items()
            if all(part in request for part in about)
            and not re.search(f"{MARK} (a|differently|work)", answer)
        }

    for address in (KIT, f"{SPACE}/{KIT}", f"{SPACE}/{TWIN}"):
        assert not unseen(answers, f'"name": "{address}", "', "v1")
        assert not unseen(answers, f'get_kit {{"name": "{address}"}}')
        assert not unseen(
            answers, f'get_catalog_prompt {{"name": "{address}"}}'
        )
        assert not unseen(answers, f"read skill://v1/{address}/SKILL.md")
        assert not unseen(answers, f"read skill://v1/{address}/more.md")
        assert not unseen(answers, f"skill skill://v1/{address}/SKILL.md")
    assert all(NO_TRANSIT in r for r in unseen(answers, "resolve_kits"))
    assert not unseen(answers, "search_kit_content", "always")
    for listing in (
        "evaluate_catalog",
        "list resources",
        "list skills",
        "list prompts",
        "list_catalog_prompts",
    ):
        assert any(KIT in a for r, a in answers.items() if listing in r), (
            listing
        )

    reads = [
        url
        for method, path, url in _requests(server.app)
        if method == "GET"
        and path.startswith(
            ("/api/kits", "/api/prompts", "/api/search", "/api/spaces/{space}")
        )
        and KIT in url
        and not re.search(
            "no-such-|space=company|spaces/company|offered=true", url
        )
    ]
    assert len(reads) == 8
    for url in [*reads, "/api/kits", "/api/prompts", "/api/metrics/overview"]:
        response = server.rest("member", "GET", url)
        assert response.status_code == 200, (url, response.text)
        assert MARK in response.text, url
