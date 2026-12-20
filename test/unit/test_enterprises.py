#
# sonar-tools tests
# Copyright (C) 2026 Olivier Korach
# mailto:olivier.korach AT gmail DOT com
#
# This program is free software; you can redistribute it and/or
# modify it under the terms of the GNU Lesser General Public
# License as published by the Free Software Foundation; either
# version 3 of the License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
# Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this program; if not, write to the Free Software Foundation,
# Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.
#

"""Tests of the SonarQube Cloud enterprise support (SonarQube Cloud API is mocked)"""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from cli import config
import cli.options as opt
from sonar import enterprises, exceptions
from sonar.api.manager import ApiManager


def _resp(data: object) -> SimpleNamespace:
    return SimpleNamespace(text=json.dumps(data))


def _endpoint(answers: dict[str, object]) -> MagicMock:
    ep = MagicMock()
    ep.is_sonarcloud.return_value = True
    ep.api.v2_base_url.return_value = "https://api.sonarcloud.io"
    ep.get.side_effect = lambda api, **_: _resp(answers[api])
    return ep


def test_enterprise_not_on_server() -> None:
    ep = MagicMock()
    ep.is_sonarcloud.return_value = False
    with pytest.raises(exceptions.UnsupportedOperation):
        enterprises.Enterprise.get_object(ep, "acme")


def test_enterprise_not_found() -> None:
    ep = _endpoint({"/enterprises/enterprises": []})
    with pytest.raises(exceptions.ObjectNotFound):
        enterprises.Enterprise.get_object(ep, "acme")


def test_enterprise_portfolios() -> None:
    ep = _endpoint(
        {
            "/enterprises/enterprises": [{"id": "e1", "key": "acme"}],
            "/enterprises/portfolios": {"portfolios": [{"id": "p1", "name": "P1", "description": "d", "projects": ["a"], "empty": ""}]},
        }
    )
    ent = enterprises.Enterprise.get_object(ep, "acme")
    assert ent.export() == {"portfolios": [{"name": "P1", "description": "d", "projects": ["a"]}]}


def test_export_enterprise_config(tmp_path: object) -> None:
    ent = MagicMock()
    ent.organization_keys.return_value = ["org1", "org2"]
    ent.export.return_value = {"portfolios": [{"name": "P1"}]}
    ep = MagicMock()
    ep.basics.return_value = {"edition": "sonarcloud", "url": "https://sonarcloud.io"}
    out = str(tmp_path / "out.json")

    def fake_export(endpoint: object, what: list[str], **kwargs: object) -> None:
        assert "portfolios" not in what
        with open(kwargs[opt.REPORT_FILE], "w", encoding="utf-8") as fd:
            json.dump({"platform": {}, "projects": [{"key": f"{kwargs['org']}-proj"}]}, fd)

    with (
        patch.object(enterprises.Enterprise, "get_object", return_value=ent),
        patch.object(config.platform, "Platform", return_value=MagicMock()),
        patch.object(config, "export_config", side_effect=fake_export),
    ):
        config.export_enterprise_config(
            ep, ["projects", "portfolios"], **{opt.ENTERPRISE: "acme", opt.REPORT_FILE: out, opt.FORMAT: "json", opt.URL: "https://sonarcloud.io"}
        )
    with open(out, encoding="utf-8") as fd:
        data = json.load(fd)
    assert data["enterprise"] == {"acme": {"portfolios": [{"name": "P1"}]}}
    assert [o["key"] for o in data["organizations"]] == ["org1", "org2"]
    assert data["organizations"][1]["projects"] == [{"key": "org2-proj"}]
    assert "platform" in data


def test_enterprise_option_errors() -> None:
    import utilities as tutil  # pylint: disable=import-outside-toplevel
    from sonar import errcodes as e  # pylint: disable=import-outside-toplevel

    token = "squ_" + "0" * 40
    # Not on SonarQube Server
    assert tutil.run_cmd(config.main, f"sonar-config -u http://localhost:9000 -t {token} --enterprise acme --export -f /tmp/x.json") == e.ARGS_ERROR
    # Exclusive with organization
    cmd = f"sonar-config -u https://sonarcloud.io -t {token} --enterprise acme -o org --export -f /tmp/x.json"
    assert tutil.run_cmd(config.main, cmd) == e.ARGS_ERROR


@pytest.mark.parametrize(
    "url,expected",
    [
        ("https://sonarcloud.io", "https://api.sonarcloud.io"),
        ("https://sc-staging.io", "https://api.sc-staging.io"),
        ("https://sonarqube.us", "https://api.sonarqube.us"),
    ],
)
def test_api_base_url(url: str, expected: str) -> None:
    """The v2 API host is derived from the platform URL, for enterprises and for the organization endpoints"""
    ep = MagicMock()
    ep.local_url = url
    assert ApiManager(ep).v2_base_url() == expected


def test_write_empty_sections_is_valid_json() -> None:
    """A section with nothing to export (eg no groups on that organization) must not break the JSON file"""
    import io  # pylint: disable=import-outside-toplevel
    from queue import Queue  # pylint: disable=import-outside-toplevel
    from sonar.utilities import WRITE_END  # pylint: disable=import-outside-toplevel

    fd = io.StringIO()
    fd.write("{")
    for i, section in enumerate(("groups", "qualityGates", "licenseProfiles")):
        q: Queue = Queue()
        q.put(WRITE_END)
        if i:
            fd.write(",")
        config.write_objects(q, fd, section, {})
    fd.write("}")
    assert json.loads(fd.getvalue()) == {"groups": {}, "qualityGates": {}, "licenseProfiles": {}}


def test_cache_clear_resets_complete_flag() -> None:
    """After clearing caches (eg between 2 organizations), a cache must not be considered complete anymore"""
    from sonar.util import cache as cache_mod  # pylint: disable=import-outside-toplevel

    ep = MagicMock()
    ep.local_url = "https://sonarcloud.io"
    c = cache_mod.Cache()
    c.set_complete(ep, True)
    assert c.is_complete(ep)
    c.clear()
    assert not c.is_complete(ep)
