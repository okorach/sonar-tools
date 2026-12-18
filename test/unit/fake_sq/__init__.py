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
"""Fake SonarQube Server so that unit tests run in CI without any SonarQube instance. See README.md"""

from . import aggregations, devops, findings, identity, permissions, projects, quality, routes, rules, settings, aggregation_seeds  # noqa: F401  (registers the fake APIs and seeds)
from .profiles import PROFILES, Profile
from .server import ApiError, FakeSonarQube, Request, Store, install, route, seeder

__all__ = ["PROFILES", "ApiError", "FakeSonarQube", "Profile", "Request", "Store", "install", "route", "seeder"]
