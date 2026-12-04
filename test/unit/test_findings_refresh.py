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

"""Offline tests of findings refresh and comparison (issue #2486)"""

import json
from collections.abc import Generator
from typing import Optional
from unittest.mock import MagicMock, patch

import pytest

from sonar.api.manager import ApiManager
from sonar.issues import Issue
from sonar.projects import Project
from sonar.util import constants as c

PROJECT = "some-project"
_DATES = {"creationDate": "2025-01-01T10:00:00+0000", "updateDate": "2025-01-01T10:00:00+0000"}


@pytest.fixture(autouse=True)
def _no_project_lookup() -> Generator[None]:
    """Avoids looking up the project main branch on the fake platform"""
    with patch.object(Project, "get_object"):
        yield


def _endpoint(cloud: bool, edition: Optional[str] = None) -> MagicMock:
    """Returns a fake platform with a real API manager"""
    endpoint = MagicMock()
    endpoint.local_url = f"http://fake-{cloud}-{edition}"
    endpoint.organization = "some-org" if cloud else None
    endpoint.is_sonarcloud.return_value = cloud
    endpoint.is_mqr_mode.return_value = False
    endpoint.version.return_value = (0, 0, 0) if cloud else (2025, 4, 0)
    endpoint.edition.return_value = edition or (c.SC if cloud else c.EE)
    endpoint.api = ApiManager(endpoint)
    return endpoint


def _payload(key: str, **kwargs: str) -> dict[str, str]:
    """Returns an issue payload without hash, as for file level issues"""
    return {
        "key": key,
        "rule": "python:S1",
        "project": PROJECT,
        "component": f"{PROJECT}:file.py",
        "message": "msg",
        "status": "OPEN",
        **_DATES,
    } | kwargs


@pytest.mark.parametrize(
    ("cloud", "edition", "branch_data", "expected"),
    [
        (True, None, {"branch": "dev"}, {"branch": "dev", "componentKeys": PROJECT}),
        (False, None, {"branch": "dev"}, {"branch": "dev", "components": PROJECT}),
        (False, None, {"pullRequest": "12"}, {"pullRequest": "12", "components": PROJECT}),
        (False, c.CE, {"branch": "main"}, {}),
    ],
)
def test_issue_refresh_params(cloud: bool, edition: Optional[str], branch_data: dict[str, str], expected: dict[str, str]) -> None:
    """Refreshing an issue searches it on its branch or pull request"""
    issue = Issue(_endpoint(cloud, edition), _payload(f"KEY-{cloud}-{edition}-{branch_data}", **branch_data))
    response = MagicMock(text=json.dumps({"issues": [_payload(issue.key, hash="abcd")]}))
    with patch.object(Issue, "get", return_value=response) as mock_get:
        issue.refresh()
    params = mock_get.call_args.kwargs["params"]
    assert params == {"issues": issue.key, "additionalFields": "_all"} | expected
    assert issue.hash == "abcd"
    assert (issue.branch, issue.pull_request) == (branch_data.get("branch"), branch_data.get("pullRequest"))


def test_issue_refresh_not_found() -> None:
    """Refreshing an issue that is not returned by the search keeps its data"""
    issue = Issue(_endpoint(cloud=True), _payload("KEY-NOT-FOUND", branch="dev"))
    with patch.object(Issue, "get", return_value=MagicMock(text=json.dumps({"issues": []}))):
        assert issue.refresh() is issue
    assert issue.message == "msg"


def test_no_refresh_on_different_rules() -> None:
    """Findings of different rules are not refreshed when compared"""
    endpoint = _endpoint(cloud=True)
    issue = Issue(endpoint, _payload("KEY-A", branch="dev"))
    other = Issue(endpoint, _payload("KEY-B", branch="dev") | {"rule": "python:S2"})
    with patch.object(Issue, "refresh") as mock_refresh:
        assert not issue.strictly_identical_to(other)
    mock_refresh.assert_not_called()


def test_comment_without_login() -> None:
    """Comments without author, e.g. from deleted users, are collected"""
    comment = {"key": "C1", "createdAt": "2025-01-01T10:00:00+0000", "markdown": "text"}
    issue = Issue(_endpoint(cloud=False), _payload("KEY-COMMENT", branch="dev") | {"comments": [comment]})
    assert next(iter(issue.comments().values()))["user"] == ""
