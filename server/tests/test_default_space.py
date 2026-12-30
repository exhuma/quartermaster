"""The space for ``QM_KITS_ROOT``: when it is made, and when it is not.

That its kits arrive is tested with the runner, in ``test_built_in_runner.py``.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings
from app.spaces.default_space import create_default_space
from tests.callers import ADMIN
from tests.space_people import Person


@pytest.fixture()
def start(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> Callable[[], None]:
    """Do what the server does with ``QM_KITS_ROOT`` when it starts."""
    monkeypatch.setenv("QM_KITS_ROOT", str(tmp_path))
    monkeypatch.setenv("QM_BUILT_IN_RUNNER", "true")

    def start() -> None:
        get_settings.cache_clear()
        create_default_space(get_settings())

    return start


def test_a_restart_keeps_what_admins_changed(
    person: Callable[..., Person], start: Callable[[], None]
) -> None:
    """Ensure a restart gives nobody back what an admin took away: the access
    of everybody first, and then the whole space."""
    admin, eve = person("root", ADMIN), person("eve")
    start()
    assert eve.permissions("default") == ["read"]

    assert admin.delete("/spaces/default/roles?role=*").status_code == 204
    start()
    assert eve.permissions("default") is None

    assert admin.delete("/spaces/default").status_code == 204
    start()
    assert admin.permissions("default") is None


def test_a_space_of_somebody_else_stays_theirs(
    person: Callable[..., Person], start: Callable[[], None]
) -> None:
    """Ensure a space that already has the short name is not opened to
    everybody, and that only an admin can create it: its people would get the
    kits as soon as the setting is there."""
    ada, eve = person("ada", ADMIN), person("eve")
    body = {"slug": "default", "name": "Mine"}
    assert eve.post("/spaces", body).status_code == 403
    ada.create_space("default")
    start()
    assert eve.permissions("default") is None
    assert ada.get("/spaces/default/sources").json() == []


@pytest.mark.parametrize(
    ("root", "runner", "message"),
    [("missing", True, "is not a folder"), (".", False, "QM_BUILT_IN_RUNNER")],
)
def test_a_folder_that_nobody_can_read_stops_the_start(
    tmp_path: Path, root: str, runner: bool, message: str
) -> None:
    """Ensure the operator learns at once that no kits would arrive."""
    with pytest.raises(ValidationError, match=message):
        Settings(kits_root=tmp_path / root, built_in_runner=runner)
