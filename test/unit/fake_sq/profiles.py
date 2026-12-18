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
"""Platform profiles of the fake SonarQube: the version and edition a fake server pretends to be"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    """Identity of a fake platform. The names match the --platform pytest option (see credentials.py)"""

    name: str
    version: tuple[int, int, int]
    edition: str  #: community, developer, enterprise or datacenter
    url: str

    def version_str(self) -> str:
        """Returns the version as returned by api/server/version"""
        return ".".join(str(n) for n in self.version)


PROFILES: dict[str, Profile] = {
    p.name: p
    for p in (
        Profile("99", (9, 9, 9), "enterprise", "http://fake-sq-99:9000"),
        Profile("20251", (2025, 1, 5), "enterprise", "http://fake-sq-20251:9000"),
        Profile("20261", (2026, 1, 2), "enterprise", "http://fake-sq-20261:9000"),
        Profile("latest", (2026, 5, 0), "enterprise", "http://fake-sq-latest:9000"),
        Profile("cb", (26, 5, 0), "community", "http://fake-sq-cb:9000"),
    )
}
