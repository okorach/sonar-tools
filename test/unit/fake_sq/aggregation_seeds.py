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
"""Initial applications and portfolios of the fake SonarQube (Enterprise Edition and above)"""

from __future__ import annotations

from .aggregations import _new_portfolio
from .server import FakeSonarQube, seeder

LIVE_PROJECT = "okorach-oss_sonar-tools"
PROJECT_1 = "test:project1"


def _app(fake: FakeSonarQube, key: str, name: str, projects: dict[str, str]) -> None:
    fake.store.applications[key] = {
        "key": key,
        "name": name,
        "description": f"{name} description",
        "visibility": "private",
        "tags": [],
        "branches": {"main": {"name": "main", "isMain": True, "projects": dict(projects)}},
    }


def _portfolio(fake: FakeSonarQube, key: str, name: str, parent: str | None = None) -> dict:
    p = _new_portfolio(key, name, parent, visibility="private")
    fake.store.portfolios[key] = p
    return p


@seeder
def seed_aggregations(fake: FakeSonarQube) -> None:
    """Applications and portfolios used by the tests. They only exist on editions that have them"""
    if fake.edition not in ("enterprise", "datacenter"):
        return
    projects = fake.store.projects
    main = {k: next(b["name"] for b in projects[k]["branches"].values() if b["isMain"]) for k in (LIVE_PROJECT, PROJECT_1) if k in projects}
    _app(fake, "APP_TEST", "APP_TEST", main)
    _app(fake, "FE-BE", "FE-BE", main)

    fav = _portfolio(fake, "PORT_FAV_PROJECTS", "Favorite projects")
    fav["mode"] = "MANUAL"
    fav["projects"] = {k: set() for k in main}
    allp = _portfolio(fake, "PORTFOLIO_ALL", "All projects")
    allp["mode"] = "REGEXP"
    allp["regexp"] = ".*"
    allp["apps"] = {"APP_TEST": set()}

    corp = _portfolio(fake, "CORP-INSURANCE", "Corporate insurance")
    health = _portfolio(fake, "CORP-INSURANCE-HEALTH", "Health insurance")
    health["mode"] = "MANUAL"
    health["projects"] = {k: set() for k in main}
    corp["refs"].append(health["key"])
    sub = _portfolio(fake, "CORP-INSURANCE-LIFE", "Life insurance", parent="CORP-INSURANCE")
    sub["mode"] = "TAGS"
    sub["tags"] = ["life"]
    banking = _portfolio(fake, "Banking", "Banking")
    banking["mode"] = "MANUAL"
    banking["projects"] = {k: set() for k in main}
