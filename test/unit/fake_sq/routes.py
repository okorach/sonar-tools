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
"""Core APIs of the fake SonarQube: platform identity, authentication and the projects, as the reference example of a stateful API.
To fake more APIs, register more handlers with @route in a module imported by __init__.py"""

from __future__ import annotations

import itertools
import math
from typing import Any

from .server import ApiError, FakeSonarQube, Request, route, seeder


def paginate(req: Request, field_name: str, items: list[Any], v2: bool = False) -> dict[str, Any]:
    """Builds a SonarQube paginated answer (paging + items). API v1 uses p and ps, API v2 pageIndex and pageSize"""
    page = int(req.params.get("pageIndex", req.params.get("p", 1)))
    size = int(req.params.get("pageSize", req.params.get("ps", 100)))
    start = (page - 1) * size
    page_items = list(itertools.islice(items, start, start + size))
    return {"page" if v2 else "paging": {"pageIndex": page, "pageSize": size, "total": len(items)}, field_name: page_items}


def nbr_pages(req: Request, items: list[Any]) -> int:
    """Number of pages needed to return all items"""
    return max(1, math.ceil(len(items) / int(req.params.get("ps", 100))))


def require(req: Request, name: str) -> str:
    """Returns a mandatory parameter or raises the error SonarQube raises when missing"""
    if name not in req.params:
        raise ApiError(400, f"The '{name}' parameter is missing")
    return req.params[name]


@route("GET", "/api/server/version")
def server_version(fake: FakeSonarQube, _: Request) -> str:
    """Server version, as plain text"""
    return fake.profile.version_str()


@route("GET", "/api/system/status")
def system_status(fake: FakeSonarQube, _: Request) -> dict[str, str]:
    """Server status"""
    return {"id": "fake-server-id", "version": fake.profile.version_str(), "status": "UP"}


@route("GET", "/api/system/info")
def system_info(fake: FakeSonarQube, _: Request) -> dict[str, Any]:
    """System info"""
    return {
        "System": {"Server ID": "fake-server-id", "Version": fake.profile.version_str(), "Edition": fake.edition.capitalize()},
        "Statistics": {"edition": fake.edition},
        "Database": {"Database": "PostgreSQL", "Database Version": "15.4"},
        "Plugins": {"python": "5.9.0.12345 (Python Code Quality and Security)", "java": "8.9.0.12345 (Java Code Quality and Security)"},
    }


@route("GET", "/api/navigation/global")
def navigation_global(fake: FakeSonarQube, _: Request) -> dict[str, Any]:
    """Global navigation data"""
    return {"edition": fake.edition, "version": fake.profile.version_str(), "canAdmin": True}


@route("GET", "/api/users/current")
def users_current(fake: FakeSonarQube, _: Request) -> dict[str, Any]:
    """The user that owns the token"""
    return {k: v for k, v in fake.store.users["admin"].items() if k not in ("groups", "scmAccounts")} | {
        "isLoggedIn": True,
        "permissions": {"global": ["admin"]},
    }


@route("GET", "/api/settings/values")
def settings_values(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Global settings values"""
    keys = [k for k in req.params.get("keys", "").split(",") if k]
    return {"settings": [{"key": k, "value": v} for k, v in fake.store.settings.items() if not keys or k in keys]}


@route("GET", "/api/v2/clean-code-policy/mode", since=(10, 8, 0))
def clean_code_mode(fake: FakeSonarQube, _: Request) -> dict[str, str]:
    """MQR mode (the fake platforms use MQR by default)"""
    return {"mode": fake.store.mqr_mode}


@route("PATCH", "/api/v2/clean-code-policy/mode", since=(10, 8, 0))
def clean_code_set_mode(fake: FakeSonarQube, req: Request) -> None:
    """Sets the MQR mode"""
    mode = (req.body or {}).get("mode", req.params.get("mode"))
    if mode not in ("MQR", "STANDARD_EXPERIENCE"):
        raise ApiError(400, f"Value of parameter 'mode' ({mode}) must be one of: [MQR, STANDARD_EXPERIENCE]")
    fake.store.mqr_mode = mode


@route("GET", "/api/settings/list_definitions")
def settings_list_definitions(_: FakeSonarQube, __: Request) -> dict[str, Any]:
    """Setting definitions (none faked yet)"""
    return {"definitions": []}


@seeder
def seed_settings(fake: FakeSonarQube) -> None:
    """A few global settings"""
    fake.store.settings.update({"projects.default.visibility": "public", "sonar.core.serverBaseURL": fake.url})
