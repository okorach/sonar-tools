#
# sonar-tools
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

"""Abstraction of the SonarQube Cloud enterprise concept (a group of organizations)"""

from __future__ import annotations

import json
from urllib.parse import urlparse
from typing import TYPE_CHECKING, Any

import sonar.logging as log
from sonar import exceptions

if TYPE_CHECKING:
    from sonar.platform import Platform
    from sonar.util.types import ApiPayload, ObjectJsonRepr

_ENTERPRISES_API = "/enterprises/enterprises"
_ORGANIZATIONS_API = "/enterprises/enterprise-organizations"
_PORTFOLIOS_API = "/enterprises/portfolios"
_NOT_SUPPORTED = "Enterprises only exist in SonarQube Cloud"

_PORTFOLIO_EXPORTED_FIELDS = ("name", "description", "visibility", "selection", "projects", "tags", "regexp")


def api_base_url(endpoint: Platform) -> str:
    """Returns the host serving the v2 APIs of the SonarQube Cloud instance (api.sonarcloud.io, api.sc-staging.io, ...)"""
    parsed = urlparse(endpoint.local_url)
    return f"{parsed.scheme}://api.{parsed.hostname}"


class Enterprise:
    """Abstraction of the SonarQube Cloud enterprise concept"""

    def __init__(self, endpoint: Platform, key: str, data: ApiPayload) -> None:
        self.endpoint = endpoint
        self.key = key
        self.sq_json = data
        self.id: str = data["id"]

    def __str__(self) -> str:
        return f"enterprise key '{self.key}'"

    @staticmethod
    def __get(endpoint: Platform, api: str, **params: Any) -> Any:
        return json.loads(endpoint.get(api, params=params, base_url=api_base_url(endpoint)).text)

    @classmethod
    def get_object(cls, endpoint: Platform, key: str) -> Enterprise:
        """Reads an enterprise from SonarQube Cloud

        :raises UnsupportedOperation: if the platform is not SonarQube Cloud
        :raises ObjectNotFound: if the enterprise does not exist or the user can't see it
        """
        if not endpoint.is_sonarcloud():
            raise exceptions.UnsupportedOperation(_NOT_SUPPORTED)
        data = cls.__get(endpoint, _ENTERPRISES_API, enterpriseKey=key)
        data = data.get("enterprises", data) if isinstance(data, dict) else data
        if not data:
            raise exceptions.ObjectNotFound(key, f"Enterprise '{key}' does not exist or user is not allowed to see it")
        return cls(endpoint, key, data[0])

    def organization_keys(self) -> list[str]:
        """Returns the keys of the organizations that are part of the enterprise"""
        from sonar import organizations  # pylint: disable=import-outside-toplevel

        data = self.__get(self.endpoint, _ORGANIZATIONS_API, enterpriseId=self.id)
        items = data.get("organizations", data) if isinstance(data, dict) else data
        ids = [i.get("organizationId") or i.get("id") for i in items]
        keys = []
        for org in organizations.Organization.search(self.endpoint).values():
            if org.sq_json.get("id") in ids or org.key in ids:
                keys.append(org.key)
        if len(keys) < len(ids):  # The v1 search does not expose ids, resolve the missing ones one by one
            for org in organizations.Organization.search(self.endpoint).values():
                if org.key not in keys and org._resolve_id() in ids:  # pylint: disable=protected-access
                    keys.append(org.key)
        log.info("%s has %d organizations: %s", self, len(keys), keys)
        return sorted(keys)

    def export_portfolios(self) -> list[ObjectJsonRepr]:
        """Exports the portfolios defined at the enterprise level"""
        data = self.__get(self.endpoint, _PORTFOLIOS_API, enterpriseId=self.id)
        items = data.get("portfolios", data) if isinstance(data, dict) else data
        return [{k: p[k] for k in _PORTFOLIO_EXPORTED_FIELDS if p.get(k) not in (None, "", [])} for p in items]

    def export(self) -> ObjectJsonRepr:
        """Exports the enterprise level configuration"""
        return {"portfolios": self.export_portfolios()}
