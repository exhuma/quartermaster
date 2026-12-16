"""Tests for the /api/integration payload, including auth-less mode.

The integration endpoint feeds the web UI's "how to connect an agent" page.
In auth-less mode it must advertise ``auth_disabled`` and never read the
now-optional provider config.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.routers import integration


def _fake_settings() -> SimpleNamespace:
    return SimpleNamespace(
        auth_disabled=False,
        server_origin="https://instructions.example.com",
        oidc_issuer="https://auth.example.com/realms/master",
        webui_oidc_client_id="quartermaster-webui",
        mcp_client_id="quartermaster-cli",
        oauth_scopes=["openid", "profile", "email"],
        oauth_metadata_url="https://instructions.example.com/.well-known/x",
        copilot_auth_enabled=False,
    )


def _fake_noauth_settings() -> SimpleNamespace:
    # No provider attributes at all: the endpoint must not touch them.
    return SimpleNamespace(
        auth_disabled=True,
        server_origin="http://localhost:8000",
    )


def test_integration_reports_provider_when_auth_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(integration, "get_settings", _fake_settings)
    body = integration.integration()
    assert body["auth_disabled"] is False
    assert body["oidc_issuer"] == "https://auth.example.com/realms/master"
    assert body["mcp_url"] == "https://instructions.example.com/kits/mcp"
    assert body["mcp_client_id"] == "quartermaster-cli"
    assert body["agents_md_block"].startswith("## Quartermaster")


def test_integration_auth_disabled_nulls_provider(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(integration, "get_settings", _fake_noauth_settings)
    body = integration.integration()
    assert body["auth_disabled"] is True
    assert body["oidc_issuer"] is None
    assert "Context:" in body["agents_md_block"]
    assert body["copilot_auth_enabled"] is False
    # Non-auth fields are still populated.
    assert body["mcp_url"] == "http://localhost:8000/kits/mcp"
    assert body["client_registration_url"] == (
        "http://localhost:8000/api/clients"
    )
