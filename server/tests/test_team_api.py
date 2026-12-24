"""The team pages, what they change and the kit finder, over REST.

The whole application runs against a local identity provider; every caller is
a token with roles.
"""

import logging
import shutil
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import retrieval_index
from app.config import get_settings
from app.main import create_app
from app.media_types import VENDOR_MEDIA_TYPE
from tests.team_catalogs import ADMIN, EDITOR, configure_layers, write_kit
from tests.word_embedder import WordEmbedder

DESIGN = ("r-design",)
PROGRAMMING = ("r-programming",)

RULES = {
    "company": 'mandatory = ["tone", "ghost"]\n',
    "design": (
        "# Kept by the design team\n"
        'mandatory = ["brand", "accessibility", "legal/contracts"]\n\n'
        "[offer]\nux = 2026-12-01\nicons = 2026-12-05\n\n"
        '[subscribe]\n"programming/accessibility" = "v1"\n'
    ),
    "programming": (
        "[offer]\naccessibility = 2026-12-03\n\n"
        '[subscribe]\n"design/ux" = "v1"\n'
    ),
    "events": 'mandatory = ["plan"]\n[subscribe]\n"design/ux" = "v1"\n',
}


@pytest.fixture()
def layers(
    tmp_path: Path, provider: Any, monkeypatch: pytest.MonkeyPatch
) -> Iterator[dict[str, Path]]:
    """Five layers: company-wide, the design, programming and legal teams,
    and an events team whose catalog is read-only (kept in git)."""
    found = configure_layers(
        monkeypatch,
        tmp_path,
        {
            "company": None,
            "design": "r-design",
            "programming": "r-programming",
            "legal": "r-legal",
            "events": "r-events",
        },
        extras={
            "design": 'title = "Design studio"\n',
            "legal": 'title = "Legal"\n',
            "events": (
                'readonly = true\nsource_url = "https://git.example/events"\n'
            ),
        },
        OIDC_ISSUER=provider.keycloak,
        OIDC_AUDIENCE="quartermaster",
        PROMPTS_ROOT=str(tmp_path / "prompts"),
        PRIVATE_PROMPTS_ROOT=str(tmp_path / "private-prompts"),
        APP_TOKENS_PATH=str(tmp_path / "tokens.json"),
        METRICS_LOCAL_DB_PATH=str(tmp_path / "metrics.db"),
        DAV_REQUIRE_TLS="false",
        WEBUI_DIST="/nonexistent",
        EMBEDDINGS_CACHE_DIR=str(tmp_path / "embeddings"),
    )
    for layer, text in RULES.items():
        (found[layer] / "catalog.toml").write_text(text)
    write_kit(found["company"], "tone", "answer letters")
    write_kit(found["company"], "data-protection", "handle personal data")
    write_kit(found["design"], "brand", "paint walls")
    write_kit(found["design"], "ux", "lay out screens")
    write_kit(found["design"], "icons", "draw icons")
    write_kit(found["programming"], "accessibility", "build accessible pages")
    write_kit(found["programming"], "checks", "check programs")
    write_kit(found["legal"], "contracts", "read contracts")
    write_kit(found["events"], "plan", "plan parties")
    yield found
    retrieval_index.clear_caches()
    get_settings.cache_clear()


def _sender(provider: Any) -> Callable[..., Any]:
    """Return ``send(roles, method, url, json=None)`` for the application."""
    client = TestClient(
        create_app(),
        headers={"User-Agent": "Mozilla/5.0", "Accept": VENDOR_MEDIA_TYPE},
    )

    def send(
        roles: tuple[str, ...], method: str, url: str, json: Any = None
    ) -> Any:
        token = provider.keycloak_token(realm_access={"roles": list(roles)})
        return client.request(
            method,
            url,
            headers={"Authorization": f"Bearer {token}"},
            json=json,
        )

    return send


@pytest.fixture()
def call(layers: dict[str, Path], provider: Any) -> Callable[..., Any]:
    """``call(roles, method, url, json=None)`` sends one request."""
    return _sender(provider)


def _subscribers(page: dict[str, Any]) -> dict[str, list[str]]:
    """Return the ids of the teams that subscribe, by offered kit."""
    return {
        o["kit"]: [team["id"] for team in o["subscribers"]]
        for o in page["offers"]
    }


def test_a_team_page_shows_what_only_its_members_get(
    call: Callable[..., Any],
) -> None:
    """
    Ensure the page of a team lists what a member of that team alone gets:
    the kits mandatory by it and by the company, one the team lost sight of,
    how many other kits match by task, and what it subscribes to and offers.
    A caller in two teams learns nothing of the other team's kits from it.
    """
    page = call((*DESIGN, *PROGRAMMING), "GET", "/api/teams/design").json()

    assert (page["id"], page["title"], page["may_edit"]) == (
        "design",
        "Design studio",
        False,
    )
    assert page["git"] is None
    mandatory = {e["address"]: e for e in page["agents_get"]["mandatory"]}
    assert list(mandatory) == ["brand", "accessibility", "tone"]
    assert mandatory["brand"]["removable"] is True
    assert mandatory["brand"]["description"] == "How to paint walls, v1."
    assert mandatory["brand"]["mandatory_by"] == [
        {"scope": "team", "team": "design", "title": "Design studio"}
    ]
    assert mandatory["accessibility"]["source"] == {
        "kind": "subscribed",
        "team": "programming",
        "title": "programming",
    }
    assert mandatory["tone"]["removable"] is False
    assert mandatory["tone"]["mandatory_by"] == [
        {"scope": "company-wide", "team": None, "title": None}
    ]
    assert page["agents_get"]["unseen"] == [
        {"address": "legal/contracts", "team": "legal", "team_title": "Legal"}
    ]
    # data-protection, ux and icons; "checks" is programming's alone.
    assert page["agents_get"]["other_kits"] == 3
    assert page["subscriptions"] == [
        {
            "address": "programming/accessibility",
            "team": {"id": "programming", "title": "programming"},
            "description": "How to build accessible pages, v1.",
            "version": "v1",
            "latest_version": "v1",
            "available": True,
        }
    ]
    assert _subscribers(page) == {"ux": ["programming", "events"], "icons": []}
    assert page["offers"][0]["since"] == "2026-12-01"
    assert page["problems"] == []


def test_the_teams_list_holds_only_the_callers_own_teams(
    call: Callable[..., Any],
) -> None:
    """Ensure the list names the caller's teams, with what the page needs to
    offer changes: the right, and git-managed catalogs."""
    teams = call((*DESIGN, "r-events", EDITOR), "GET", "/api/teams").json()

    assert [(t["id"], t["may_edit"], t["editable_here"]) for t in teams] == [
        ("design", True, True),
        ("events", True, False),
    ]
    assert teams[1]["git"] == {
        "source_url": "https://git.example/events",
        "rules_file": "catalog.toml",
    }
    assert "role" not in str(teams)
    assert call((), "GET", "/api/teams").json() == []


@pytest.mark.parametrize("roles", [(), PROGRAMMING, (ADMIN, EDITOR)])
def test_a_team_the_caller_is_not_in_does_not_exist(
    call: Callable[..., Any], roles: tuple[str, ...]
) -> None:
    """Ensure every read of another team answers as for a made-up one."""
    for suffix in ("", "/mandatory-candidates"):
        other = call(roles, "GET", f"/api/teams/design{suffix}")
        made_up = call(roles, "GET", f"/api/teams/nothing{suffix}")
        assert other.status_code == made_up.status_code == 404
        assert other.json()["detail"].replace("design", "x") == made_up.json()[
            "detail"
        ].replace("nothing", "x")


def test_the_candidates_are_the_audiences_kits_that_are_not_mandatory_yet(
    call: Callable[..., Any],
) -> None:
    """Ensure the search leaves out kits that are mandatory already or that
    the team's audience does not see, matches words in address and
    description, and honours the limit."""
    base = "/api/teams/design/mandatory-candidates"

    found = call(DESIGN, "GET", base).json()
    assert [c["address"] for c in found] == ["data-protection", "icons", "ux"]
    assert found[0]["source"]["kind"] == "company-wide"
    by_description = call(DESIGN, "GET", f"{base}?q=SCREENS lay").json()
    assert [c["address"] for c in by_description] == ["ux"]
    assert call(DESIGN, "GET", f"{base}?limit=1").json() == found[:1]
    assert call(DESIGN, "GET", f"{base}?q=checks").json() == []


def test_the_company_page_is_for_everybody_and_names_unseen_entries_to_admins(
    call: Callable[..., Any],
) -> None:
    """Ensure everybody reads the company-wide list, and only an admin may
    change it or sees the entries that point nowhere."""
    member = call(DESIGN, "GET", "/api/company-catalog").json()
    admin = call((ADMIN,), "GET", "/api/company-catalog").json()

    assert member["id"] is None
    assert [e["address"] for e in member["agents_get"]["mandatory"]] == ["tone"]
    assert member["agents_get"]["other_kits"] == 1
    assert (member["may_edit"], member["agents_get"]["unseen"]) == (False, [])
    assert [e["removable"] for e in member["agents_get"]["mandatory"]] == [
        False
    ]
    assert admin["may_edit"] is True
    assert [e["removable"] for e in admin["agents_get"]["mandatory"]] == [True]
    assert [u["address"] for u in admin["agents_get"]["unseen"]] == ["ghost"]
    assert call(
        DESIGN, "GET", "/api/company-catalog/mandatory-candidates"
    ).json() == [
        {
            "address": "data-protection",
            "description": "How to handle personal data, v1.",
            "source": {"kind": "company-wide", "team": None, "title": None},
        }
    ]


# ---------------------------------------------------------------------------
# Changes
# ---------------------------------------------------------------------------

DESIGN_EDITOR = (*DESIGN, EDITOR)
MANDATORY = "/api/teams/design/mandatory"
OFFER = "/api/teams/design/offers/brand"
SUBSCRIPTION = "/api/teams/design/subscriptions/programming/accessibility"
V1 = {"version": "v1"}


def _file(layers: dict[str, Path], layer: str) -> str:
    return (layers[layer] / "catalog.toml").read_text()


@pytest.mark.parametrize(
    ("roles", "method", "url", "body", "status"),
    [
        (DESIGN, "PUT", f"{MANDATORY}/ux", None, 403),
        (DESIGN, "DELETE", f"{MANDATORY}/brand", None, 403),
        (DESIGN, "PUT", OFFER, None, 403),
        (DESIGN, "PUT", SUBSCRIPTION, V1, 403),
        ((*PROGRAMMING, EDITOR), "DELETE", OFFER, None, 404),
        ((*PROGRAMMING, EDITOR), "DELETE", SUBSCRIPTION, None, 404),
        (
            ("r-events", EDITOR),
            "DELETE",
            "/api/teams/events/subscriptions/design/ux",
            None,
            403,
        ),
        ((*PROGRAMMING, EDITOR), "PUT", f"{MANDATORY}/ux", None, 404),
        ((ADMIN,), "PUT", f"{MANDATORY}/ux", None, 404),
        ((ADMIN, EDITOR), "DELETE", f"{MANDATORY}/brand", None, 404),
        (
            ("r-events", EDITOR),
            "PUT",
            "/api/teams/events/mandatory/plan",
            None,
            403,
        ),
        (
            ("r-events", EDITOR),
            "DELETE",
            "/api/teams/events/mandatory/plan",
            None,
            403,
        ),
        (
            DESIGN_EDITOR,
            "PUT",
            "/api/company-catalog/mandatory/data-protection",
            None,
            403,
        ),
        ((EDITOR,), "DELETE", "/api/company-catalog/mandatory/tone", None, 403),
    ],
    ids=[
        "member without editor role: make mandatory",
        "member without editor role: stop",
        "member without editor role: offer",
        "member without editor role: subscribe",
        "editor of another team: withdraw an offer",
        "editor of another team: unsubscribe",
        "git-managed team: unsubscribe",
        "editor of another team: make mandatory",
        "admin who is no member",
        "admin and editor who are no members: stop",
        "git-managed team: make mandatory",
        "git-managed team: stop",
        "team editor: company-wide",
        "editor: company-wide",
    ],
)
def test_a_change_needs_the_right_and_changes_nothing_without_it(
    layers: dict[str, Path],
    call: Callable[..., Any],
    roles: tuple[str, ...],
    method: str,
    url: str,
    body: Any,
    status: int,
) -> None:
    """Ensure the right comes from the layer: 404 for a team the caller is not
    in, 403 without the editor role, in a git-managed catalog or for the
    company-wide one, and the files stay as they were."""
    before = {name: _file(layers, name) for name in RULES}

    response = call(roles, method, url, body)

    assert response.status_code == status, response.text
    assert {name: _file(layers, name) for name in RULES} == before


def test_making_a_kit_mandatory_is_idempotent_and_keeps_the_file_tidy(
    layers: dict[str, Path], call: Callable[..., Any]
) -> None:
    """Ensure an editor makes a kit of their team mandatory once, however it
    is spelled, and the comment of the file survives."""
    first = call(DESIGN_EDITOR, "PUT", f"{MANDATORY}/ux")
    again = call(DESIGN_EDITOR, "PUT", f"{MANDATORY}/design/ux")

    assert (first.status_code, again.status_code) == (201, 200)
    assert first.json() == again.json()
    assert first.json()["agents_get"]["mandatory"][0]["address"] == "brand"
    assert "ux" in [
        e["address"] for e in first.json()["agents_get"]["mandatory"]
    ]
    text = _file(layers, "design")
    assert text.startswith("# Kept by the design team\n")
    assert (
        'mandatory = ["brand", "accessibility", "legal/contracts", "ux"]'
        in text
    )


def test_a_mandatory_kit_of_another_team_keeps_that_teams_name(
    layers: dict[str, Path], call: Callable[..., Any]
) -> None:
    """Ensure the page can say who stopped offering a kit that was made
    mandatory by its bare name."""
    url = f"{MANDATORY}/accessibility"
    call(DESIGN_EDITOR, "DELETE", url)
    page = call(DESIGN_EDITOR, "PUT", url).json()
    assert "accessibility" in [
        e["address"] for e in page["agents_get"]["mandatory"]
    ]

    (layers["programming"] / "catalog.toml").write_text("")
    page = call(DESIGN_EDITOR, "GET", "/api/teams/design").json()
    assert {
        "address": "programming/accessibility",
        "team": "programming",
        "team_title": "programming",
    } in page["agents_get"]["unseen"]


def test_only_what_the_audience_sees_can_become_mandatory(
    layers: dict[str, Path], call: Callable[..., Any]
) -> None:
    """Ensure a kit of another team the team does not subscribe to, and one
    that does not exist, are refused alike and nothing is written."""
    before = _file(layers, "design")

    # The caller is in programming too, the audience of design is not.
    both = (*DESIGN, *PROGRAMMING, EDITOR)
    hidden = call(both, "PUT", f"{MANDATORY}/programming/checks")
    missing = call(both, "PUT", f"{MANDATORY}/programming/nothing")
    assert (hidden.status_code, missing.status_code) == (404, 404)
    assert hidden.json()["detail"].replace("checks", "x") == missing.json()[
        "detail"
    ].replace("nothing", "x")
    assert _file(layers, "design") == before


def test_stopping_a_kit_also_removes_an_entry_the_team_cannot_see_any_more(
    layers: dict[str, Path], call: Callable[..., Any]
) -> None:
    """Ensure an entry goes by the kit or by its text, also when nothing
    answers to it, and that stopping twice changes nothing more."""
    first = call(DESIGN_EDITOR, "DELETE", f"{MANDATORY}/legal/contracts")
    kit = call(DESIGN_EDITOR, "DELETE", f"{MANDATORY}/design/brand")
    again = call(DESIGN_EDITOR, "DELETE", f"{MANDATORY}/brand")

    assert (first.status_code, kit.status_code, again.status_code) == (200,) * 3
    assert first.json()["agents_get"]["unseen"] == []
    assert again.json() == kit.json()
    assert 'mandatory = ["accessibility"]' in _file(layers, "design")


def test_an_offer_gives_nobody_a_kit_until_a_team_subscribes(
    layers: dict[str, Path], call: Callable[..., Any]
) -> None:
    """Ensure offering a kit changes no other team's kits, everybody can read
    it from then on, and a subscription gives it to that team alone."""
    editor = (*PROGRAMMING, EDITOR)
    page = "/api/kits/layers/design/brand"
    section = f"{page}/versions/v1/sections/rules"
    subscription = "/api/teams/programming/subscriptions/design/brand"

    def listed(roles: tuple[str, ...]) -> set[str]:
        return {kit["name"] for kit in call(roles, "GET", "/api/kits").json()}

    assert call(editor, "GET", page).status_code == 404
    assert call(editor, "PUT", subscription, V1).status_code == 404

    made = call(DESIGN_EDITOR, "PUT", OFFER)
    again = call(DESIGN_EDITOR, "PUT", OFFER)
    assert (made.status_code, again.status_code) == (201, 200)
    assert again.json() == made.json()
    assert "brand" not in listed(editor)
    assert call((), "GET", page).json()["source"]["kind"] == "offered"
    assert "Always paint walls" in call((), "GET", section).json()["body"]
    assert call(editor, "PUT", section, {}).status_code in (403, 422)

    assert call(editor, "PUT", subscription, V1).status_code == 201
    assert call(editor, "PUT", subscription, V1).status_code == 200
    assert "brand" in listed(editor)
    assert "brand" not in listed(("r-events",))
    assert "brand" not in listed(("r-legal",))


def test_withdrawing_an_offer_takes_the_kit_from_its_subscribers(
    layers: dict[str, Path], call: Callable[..., Any]
) -> None:
    """Ensure a subscriber loses the kit but keeps a trace of the
    subscription, which counts again with a new offer."""
    url = "/api/teams/design/offers/ux"

    def subscription() -> dict[str, Any]:
        team = call(PROGRAMMING, "GET", "/api/teams/programming").json()
        (entry,) = team["subscriptions"]
        return entry

    assert subscription()["available"] is True
    page = call(DESIGN_EDITOR, "DELETE", url).json()
    assert _subscribers(page) == {"icons": []}
    lost = subscription()
    assert (lost["available"], lost["latest_version"]) == (False, None)
    assert lost["team"]["title"] == "Design studio"
    kits = call(PROGRAMMING, "GET", "/api/kits").json()
    assert "ux" not in {kit["name"] for kit in kits}

    call(DESIGN_EDITOR, "PUT", url)
    assert subscription()["available"] is True


def test_a_new_major_waits_for_the_subscriber(
    layers: dict[str, Path], call: Callable[..., Any]
) -> None:
    """Ensure a team stays on the major it subscribed to, is told of a newer
    one, can read it, and gets it by asking for it."""
    shutil.rmtree(layers["design"] / "ux")
    write_kit(layers["design"], "ux", "lay out screens", ("v1", "v2"))
    editor = (*PROGRAMMING, EDITOR)
    url = "/api/teams/programming/subscriptions/design/ux"

    def served() -> list[str]:
        kits = call(editor, "GET", "/api/kits").json()
        return next(k["versions"] for k in kits if k["name"] == "ux")

    assert served() == ["v1"]
    page = call(editor, "GET", "/api/kits/ux").json()
    assert (page["latest_version"], page["versions"]) == ("v1", ["v1", "v2"])
    assert page["offer"]["latest_version"] == "v2"
    outline = call(editor, "GET", "/api/kits/ux/versions/v2/outline").json()
    assert outline["summary"] == "How to lay out screens, v2."

    assert call(editor, "PUT", url, {"version": "v3"}).status_code == 404
    changed = call(editor, "PUT", url, {"version": "v2"})
    assert changed.status_code == 200
    assert changed.json()["subscriptions"][0]["version"] == "v2"
    assert served() == ["v2"]


def test_unsubscribing_also_ends_the_duty(
    layers: dict[str, Path], call: Callable[..., Any]
) -> None:
    """Ensure the kit leaves the team's mandatory list with the subscription,
    however it is spelled there, and that doing it twice changes nothing."""
    first = call(DESIGN_EDITOR, "DELETE", SUBSCRIPTION)
    again = call(DESIGN_EDITOR, "DELETE", SUBSCRIPTION)

    assert (first.status_code, again.status_code) == (200, 200)
    assert first.json() == again.json()
    assert first.json()["subscriptions"] == []
    assert "accessibility" not in _file(layers, "design")
    assert 'mandatory = ["brand", "legal/contracts"]' in _file(layers, "design")


def test_what_cannot_be_offered_or_subscribed_to_is_refused(
    layers: dict[str, Path], call: Callable[..., Any]
) -> None:
    """Ensure a kit that is another team's, unknown, not offered or the team's
    own is refused, hidden and unknown ones alike, with nothing written."""
    before = _file(layers, "design")
    subscriptions = "/api/teams/design/subscriptions"

    for url in (
        "/api/teams/design/offers/checks",
        "/api/teams/design/offers/nothing",
    ):
        assert call(DESIGN_EDITOR, "PUT", url).status_code == 404
    hidden = call(
        DESIGN_EDITOR, "PUT", f"{subscriptions}/programming/checks", V1
    )
    missing = call(
        DESIGN_EDITOR, "PUT", f"{subscriptions}/programming/nothing", V1
    )
    own = call(DESIGN_EDITOR, "PUT", f"{subscriptions}/design/ux", V1)
    assert {r.status_code for r in (hidden, missing, own)} == {404}
    assert hidden.json()["detail"].replace("checks", "x") == missing.json()[
        "detail"
    ].replace("nothing", "x")
    assert _file(layers, "design") == before


def test_the_list_of_offers_is_for_everybody(
    layers: dict[str, Path], call: Callable[..., Any]
) -> None:
    """Ensure anybody signed in sees every offer, the latest first, with the
    number of subscribers, but named only as far as they are the caller's
    teams, and none whose kit cannot be loaded."""
    outsider = call((), "GET", "/api/offers").json()
    member = call(PROGRAMMING, "GET", "/api/offers").json()

    assert [(o["address"], o["subscribers"]) for o in outsider] == [
        ("design/icons", 0),
        ("programming/accessibility", 1),
        ("design/ux", 2),
    ]
    assert outsider[2] == {
        "address": "design/ux",
        "team": {"id": "design", "title": "Design studio"},
        "description": "How to lay out screens, v1.",
        "since": "2026-12-01",
        "latest_version": "v1",
        "subscribers": 2,
        "subscribed_by": [],
    }
    assert member[2]["subscribed_by"] == [
        {"id": "programming", "title": "programming", "version": "v1"}
    ]
    shutil.rmtree(layers["design"] / "ux")
    assert len(call((), "GET", "/api/offers").json()) == 2


def test_a_malformed_file_is_a_conflict_and_a_failed_check_leaks_nothing(
    layers: dict[str, Path],
    call: Callable[..., Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ensure a file that cannot be understood stays as it is with a clear
    409, and an internal failure answers with a fixed message."""
    (layers["design"] / "catalog.toml").write_text("mandatory = [\n")
    broken = call(DESIGN_EDITOR, "PUT", f"{MANDATORY}/ux")
    assert broken.status_code == 409
    assert "not valid TOML" in broken.json()["detail"]
    assert _file(layers, "design") == "mandatory = [\n"

    (layers["design"] / "catalog.toml").write_text(RULES["design"])
    monkeypatch.setattr("app.catalog_rules._says", lambda *_a: False)
    failed = call(DESIGN_EDITOR, "PUT", f"{MANDATORY}/ux")
    assert failed.status_code == 500
    assert "edited file" not in failed.text
    assert "Nothing was written" in failed.json()["detail"]
    assert _file(layers, "design") == RULES["design"]


def test_company_wide_changes_are_the_admins_and_go_to_the_last_open_layer(
    tmp_path: Path, provider: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ensure with several company-wide layers a new entry is written to the
    last one that is not read-only, and an entry only a read-only layer holds
    cannot be stopped, with nothing changed."""
    found = configure_layers(
        monkeypatch,
        tmp_path,
        {"base": None, "middle": None, "top": None},
        extras={"top": "readonly = true\n"},
        OIDC_ISSUER=provider.keycloak,
        OIDC_AUDIENCE="quartermaster",
        PROMPTS_ROOT=str(tmp_path / "prompts"),
        APP_TOKENS_PATH=str(tmp_path / "tokens.json"),
        METRICS_LOCAL_DB_PATH=str(tmp_path / "metrics.db"),
        WEBUI_DIST="/nonexistent",
    )
    for layer, text in {
        "base": 'mandatory = ["a"]\n',
        "top": 'mandatory = ["b"]\n',
    }.items():
        (found[layer] / "catalog.toml").write_text(text)
    for layer, kit in (("base", "a"), ("middle", "c"), ("top", "b")):
        write_kit(found[layer], kit, f"do {kit}")
    send = _sender(provider)
    url = "/api/company-catalog/mandatory"

    added = send((ADMIN,), "PUT", f"{url}/c")
    assert added.status_code == 201
    assert [e["address"] for e in added.json()["agents_get"]["mandatory"]] == [
        "a",
        "c",
        "b",
    ]
    assert 'mandatory = ["c"]' in (found["middle"] / "catalog.toml").read_text()
    assert send((ADMIN,), "DELETE", f"{url}/b").status_code == 403
    assert send((ADMIN,), "DELETE", f"{url}/a").status_code == 200
    assert (found["base"] / "catalog.toml").read_text() == "mandatory = []\n"


# ---------------------------------------------------------------------------
# The kit finder
# ---------------------------------------------------------------------------

SUGGESTIONS = "/api/kit-suggestions"
HOUSEHOLD = "Planning dinners for a private household."


def test_the_finder_words_each_kit_and_what_the_context_left_out(
    layers: dict[str, Path],
    call: Callable[..., Any],
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """
    Ensure a context that rules out a domain shows in the answer, with the
    reason and source of every kit, and stays out of the logs.
    """
    WordEmbedder.install(monkeypatch)
    with (layers["company"] / "catalog.toml").open("a") as file:
        file.write('\n[domains.transit]\ndescription = "Bus routes."\n')
    write_kit(layers["design"], "buses", "plan bus routes")
    index = layers["design"] / "buses/v1/instructions/index.toml"
    index.write_text(f'domains = ["transit"]\n{index.read_text()}')
    for number in range(7):  # with "tone", these fill the eight places
        write_kit(layers["company"], f"letter-{number}", "answer letters")
    body = {"task": "answer letters", "context": HOUSEHOLD}

    with caplog.at_level(logging.DEBUG):
        found = call(DESIGN, "POST", SUGGESTIONS, body)
    without = call(DESIGN, "GET", f"{SUGGESTIONS}?task=answer+letters")

    assert found.status_code == 200
    assert "private household" not in caplog.text
    kits = {k["name"]: k for k in found.json()["kits"]}
    assert "buses" not in kits
    assert kits["tone"]["reason"] == {
        "task_match": True,
        "mandatory_by": [
            {"scope": "company-wide", "team": None, "title": None}
        ],
    }
    assert kits["tone"]["source"]["kind"] == "company-wide"
    assert kits["brand"]["reason"]["task_match"] is False
    assert kits["brand"]["reason"]["mandatory_by"][0]["team"] == "design"
    assert kits["brand"]["source"] == {
        "kind": "team",
        "team": "design",
        "title": "Design studio",
    }
    assert found.json()["context"]["state"] == "applied"
    assert found.json()["context"]["left_out"] == [
        {"id": "transit", "kits": 1, "mandatory": 0}
    ]
    assert without.json()["context"] == {
        "state": "none",
        "matched": [],
        "left_out": [],
    }


def test_the_finder_names_fitting_offers_the_callers_agents_miss(
    layers: dict[str, Path],
    call: Callable[..., Any],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """
    Ensure offers that fit the task and the context are listed apart from the
    kits, and none that does not fit, is subscribed to or is the team's own.
    """
    with (layers["design"] / "catalog.toml").open("a") as file:
        file.write('\n[domains.transit]\ndescription = "Bus routes."\n')

    def offers(roles: tuple[str, ...], task: str, context: str = "") -> Any:
        body = {"task": task, **({"context": context} if context else {})}
        found = call(roles, "POST", SUGGESTIONS, body).json()
        assert "design/icons" not in {kit["name"] for kit in found["kits"]}
        return [offer["address"] for offer in found["offers"]]

    assert offers(PROGRAMMING, "draw icons") == ["design/icons"]
    assert offers((), "lay out screens") == ["design/ux"]
    assert offers(PROGRAMMING, "lay out screens") == []
    assert offers(DESIGN, "draw icons") == []
    assert offers(PROGRAMMING, "bake bread") == []

    index = layers["design"] / "icons/v1/instructions/index.toml"
    index.write_text(f'domains = ["transit"]\n{index.read_text()}')
    WordEmbedder.install(monkeypatch)
    assert offers(PROGRAMMING, "draw icons") == ["design/icons"]
    assert offers(PROGRAMMING, "set up a router") == []
    assert offers(PROGRAMMING, "draw icons", HOUSEHOLD) == []
