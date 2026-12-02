"""Shared pytest fixtures and test-session environment setup."""

from __future__ import annotations

import os
import tempfile

# The kit catalog is external and QM_KITS_ROOT is required (no in-repo
# fallback). app.main builds the app — including the /dav mount, which
# reads QM_KITS_ROOT — at import time, so provide a throwaway catalog dir for
# the whole session before any test module imports the app. Individual
# tests still override QM_KITS_ROOT via monkeypatch as needed.
os.environ.setdefault(
    "QM_KITS_ROOT", tempfile.mkdtemp(prefix="quartermaster-test-kits-")
)
# create_app() refuses to start on invalid settings, so the session needs a
# minimal valid configuration (placeholder IdP; nothing contacts it).
os.environ.setdefault("QM_KEYCLOAK_URL", "https://auth.example.test")
os.environ.setdefault("QM_KEYCLOAK_REALM", "test")
os.environ.setdefault("QM_RESOURCE_BASE_URL", "http://localhost:8000")
