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
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
# Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this program; if not, write to the Free Software Foundation,
# Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.
#

"""Offline tests of the management of several active LTA versions"""

from unittest.mock import MagicMock, patch

import pytest

from sonar.audit.rules import RuleId
from sonar.platform import Platform
from sonar.util import update_center as uc

_LTA = "Long-Term Active version - LTA bug fixes"

PROPERTIES = {
    "ltaVersions": "2026.1,2026.5",
    "ltaVersion": "2026.5.1",
    "sqs": "2025.1,2025.1.1,2025.4,2025.4.1,2025.6,2026.1,2026.1.1,2026.3,2026.5,2026.5.1",
    "sonar.9.9.1.description": _LTA,
    "2025.1.1.description": _LTA,
    "2025.4.1.description": _LTA,
    "2025.6.1.description": "Bug fix",
    "2026.3.0.description": "Bug fix",
    "2026.1.1.description": _LTA,
    "2026.5.1.description": _LTA,
}

# 2027.1 is just released, without any LTA patch and not yet listed as LTA
PROPERTIES_2027 = PROPERTIES | {"sqs": PROPERTIES["sqs"] + ",2027.1", "2027.1.date": "2027-01-26"}


@pytest.mark.parametrize(
    ("properties", "expected"),
    [
        (PROPERTIES, [(2025, 4, 1), (2026, 1, 1), (2026, 5, 1)]),
        (PROPERTIES_2027, [(2026, 5, 1), (2027, 1, 0)]),
        ({}, list(uc._HARDCODED_LTAS)),
    ],
)
def test_get_ltas(properties: dict[str, str], expected: list[tuple[int, int, int]]) -> None:
    """Several LTA are active in parallel, until the next <YEAR>.1 is released"""
    with patch.object(uc, "_UPDATE_CENTER_PROPERTIES", properties):
        assert uc.get_ltas() == expected


@pytest.mark.parametrize(
    ("version", "rule_id"),
    [
        ((2025, 1, 1), RuleId.BELOW_LTA),
        ((2025, 4, 1), None),
        ((2025, 4, 0), RuleId.LTA_PATCH_MISSING),
        ((2025, 6, 1), RuleId.BELOW_LTA),
        ((2026, 1, 1), None),
        ((2026, 3, 0), RuleId.BELOW_LTA),
        ((2026, 5, 1), None),
    ],
)
def test_audit_lta(version: tuple[int, int, int], rule_id: RuleId) -> None:
    """A server on any of the active LTA is not reported as below LTA"""
    server = MagicMock(external_url="http://fake")
    server.is_sonarcloud.return_value = False
    server.version.return_value = version
    with patch.object(uc, "_UPDATE_CENTER_PROPERTIES", PROPERTIES):
        problems = Platform.audit_lta_latest(server)
    found = [p.rule_id for p in problems if p.rule_id in (RuleId.BELOW_LTA, RuleId.LTA_PATCH_MISSING)]
    assert found == ([rule_id] if rule_id else [])


@pytest.mark.parametrize(
    ("properties", "version"),
    [
        (PROPERTIES, (2027, 2, 0)),  # Version not listed in the update center
        ({}, (2026, 1, 1)),  # Update center unreachable
    ],
)
def test_audit_unknown_latest_patch(properties: dict[str, str], version: tuple[int, int, int]) -> None:
    """The audit does not fail when the latest patch of the server version is unknown"""
    server = MagicMock(external_url="http://fake")
    server.is_sonarcloud.return_value = False
    server.version.return_value = version
    with patch.object(uc, "_UPDATE_CENTER_PROPERTIES", properties):
        problems = Platform.audit_lta_latest(server)
    assert RuleId.LATEST_PATCH_MISSING not in [p.rule_id for p in problems]


def test_get_update_center_properties() -> None:
    """The properties downloaded from the update center are loaded, on all operating systems"""
    response = MagicMock(text="ltaVersions=2026.1,2026.5\nltaVersion=2026.5.1\n")
    with patch.object(uc, "_UPDATE_CENTER_PROPERTIES", None), patch.object(uc.requests, "get", return_value=response):
        assert uc.get_update_center_properties() == {"ltaVersions": "2026.1,2026.5", "ltaVersion": "2026.5.1"}
