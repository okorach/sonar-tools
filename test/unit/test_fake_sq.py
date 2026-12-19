#
# sonar-tools
# Copyright (C) 2024-2026 Olivier Korach
# mailto:olivier.korach AT gmail DOT com
#
# This program is free software; you can redistribute it and/or
# modify it under the terms of the GNU Lesser General Public
# License as published by the Free Software Foundation; either
# version 3 of the License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
# Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this program; if not, write to the Free Software Foundation,
# Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.
#
"""Tests of the fake SonarQube framework itself, and design proof that sonar-tools objects work against it"""

import pytest
import requests

from fake_sq import PROFILES, ApiError, FakeSonarQube, install, route
from sonar import exceptions, platform
from sonar.projects import Project


def test_platform_identity(fake_sq: FakeSonarQube, fake_platform: platform.Platform) -> None:
    """Version, edition and user come from the fake profile"""
    assert fake_platform.version() == fake_sq.version
    assert fake_platform.edition() == fake_sq.edition
    assert fake_platform.user() == "admin"
    assert not fake_platform.is_sonarcloud()


@pytest.mark.parametrize("name", list(PROFILES))
def test_all_profiles(name: str) -> None:
    """Every profile can be connected to, and answers with its own version and edition"""
    fake = FakeSonarQube(name)
    with install(fake):
        sq = platform.Platform(url=fake.url, token=fake.token)
        assert sq.version() == PROFILES[name].version
        assert sq.edition() == PROFILES[name].edition


def test_invalid_token(fake_sq: FakeSonarQube) -> None:
    """A wrong token is rejected like SonarQube does"""
    sq = platform.Platform(url=fake_sq.url, token="wrong")
    with pytest.raises(exceptions.SonarException):
        sq.user()


def test_no_network() -> None:
    """With the fake installed, hosts that are not faked cannot be reached"""
    with install(FakeSonarQube("latest")), pytest.raises(requests.ConnectionError):
        requests.get("http://localhost:9999/api/server/version", timeout=1)


def test_api_version_gating(fake_sq: FakeSonarQube) -> None:
    """An API restricted to some versions/editions answers 'Unknown url' elsewhere"""

    @route("GET", "/api/fake/future", since=(2999, 0, 0))
    def _future(*_: object) -> dict[str, str]:
        return {}

    @route("GET", "/api/fake/present")
    def _present(*_: object) -> dict[str, str]:
        return {"ok": "yes"}

    @route("GET", "/api/fake/broken")
    def _broken(*_: object) -> None:
        raise ApiError(400, "The 'x' parameter is missing")

    sq = platform.Platform(url=fake_sq.url, token=fake_sq.token)
    assert sq.get("api/fake/present").json() == {"ok": "yes"}
    with pytest.raises(exceptions.UnsupportedOperation):
        sq.get("api/fake/future")
    with pytest.raises(exceptions.SonarException):
        sq.get("api/fake/broken")


def test_stateful_project_lifecycle(fake_sq: FakeSonarQube, fake_platform: platform.Platform) -> None:
    """Create, read, delete: the fake keeps state, errors map to sonar-tools exceptions"""
    key = "fake-project"
    with pytest.raises(exceptions.ObjectNotFound):
        Project.get_object(fake_platform, key)
    proj = Project.create(fake_platform, key, "A fake project")
    assert key in fake_sq.store.projects
    assert Project.get_object(fake_platform, key) is proj
    with pytest.raises(exceptions.ObjectAlreadyExists):
        Project.create(fake_platform, key, "A fake project")
    proj.delete()
    assert key not in fake_sq.store.projects
    assert [r.path for r in fake_sq.requests if r.method == "POST"][-1] == "/api/projects/delete"
