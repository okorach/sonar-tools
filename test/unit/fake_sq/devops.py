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
"""Fake DevOps platform integration (ALM settings) APIs, and their initial data"""

from __future__ import annotations

from typing import Any

from .routes import require
from .server import ApiError, FakeSonarQube, Request, route, seeder

_TYPES = ("azure", "bitbucket", "bitbucketcloud", "github", "gitlab")
#: Properties returned by list_definitions, per platform type
_FIELDS = {
    "azure": ("url",),
    "bitbucket": ("url",),
    "bitbucketcloud": ("workspace", "clientId"),
    "github": ("url", "appId", "clientId"),
    "gitlab": ("url",),
}


def _add(fake: FakeSonarQube, key: str, plt_type: str, **props: str) -> None:
    fake.store.devops[key] = {"key": key, "type": plt_type} | props


@seeder
def seed_devops(fake: FakeSonarQube) -> None:
    """One DevOps platform of each type, and 2 GitHub ones"""
    _add(
        fake,
        "GitHub okorach",
        "github",
        url="https://api.github.com",
        appId="946159" if fake.version >= (10, 0, 0) else "1096234",
        clientId="Iv23liabc",
    )
    _add(fake, "GitHub 2", "github", url="https://api.github.com", appId="12345", clientId="Iv23lidef")
    _add(fake, "ADO", "azure", url="https://dev.azure.com/olivierkorach")
    _add(fake, "gitlab.com", "gitlab", url="https://gitlab.com/api/v4")
    _add(fake, "Bitbucket Server 1", "bitbucket", url="https://bitbucket.example.com")
    _add(fake, "Bitbucket Cloud 1", "bitbucketcloud", workspace="okorach", clientId="bbc-client")


@route("GET", "/api/alm_settings/list_definitions")
def list_definitions(fake: FakeSonarQube, _: Request) -> dict[str, Any]:
    """Lists the DevOps platform definitions, by type"""
    result: dict[str, list[dict[str, Any]]] = {t: [] for t in _TYPES}
    for plt in fake.store.devops.values():
        result[plt["type"]].append({"key": plt["key"]} | {f: plt[f] for f in _FIELDS[plt["type"]] if f in plt})
    return result


def _make_create(plt_type: str) -> None:
    @route("POST", f"/api/alm_settings/create_{plt_type}")
    def create(fake: FakeSonarQube, req: Request) -> None:
        key = require(req, "key")
        if key in fake.store.devops:
            raise ApiError(400, f"An ALM setting with key '{key}' already exists")
        if fake.edition in ("community", "developer") and any(p["type"] == plt_type for p in fake.store.devops.values()):
            raise ApiError(400, f"Only one {plt_type} DevOps platform is allowed in {fake.edition} edition")
        _add(fake, key, plt_type, **{k: v for k, v in req.params.items() if k in _FIELDS[plt_type]})

    @route("POST", f"/api/alm_settings/update_{plt_type}")
    def update(fake: FakeSonarQube, req: Request) -> None:
        plt = fake.store.devops.get(require(req, "key"))
        if plt is None or plt["type"] != plt_type:
            raise ApiError(404, f"ALM setting '{req.params['key']}' not found")
        plt.update({k: v for k, v in req.params.items() if k in _FIELDS[plt_type]})


for _t in _TYPES:
    _make_create(_t)


@route("POST", "/api/alm_settings/delete")
def delete(fake: FakeSonarQube, req: Request) -> None:
    """Deletes a DevOps platform definition"""
    if fake.store.devops.pop(require(req, "key"), None) is None:
        raise ApiError(404, f"ALM setting '{req.params['key']}' not found")
