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

"""Offline tests of the synchronization of hotspots into issues (issue #2491)"""

import itertools
import json
from collections.abc import Generator
from typing import Any, Optional
from unittest.mock import MagicMock, patch

import pytest

from sonar import hotspot_to_issue, syncer
from sonar.api.manager import ApiManager
from sonar.changelog import Changelog
from sonar.hotspots import Hotspot
from sonar.issues import Issue
from sonar.projects import Project
from sonar.util import constants as c

SOURCE = "source-project"
TARGET = "target-project"
_DATE = "2025-01-01T10:00:00+0000"
_LATER = "2025-06-01T10:00:00+0000"
_IDS = itertools.count()


@pytest.fixture(autouse=True)
def _fake_platform() -> Generator[None, None, None]:
    """Avoids all lookups on the fake platforms"""
    with patch.object(Project, "get_object"), patch("sonar.dependency_risks.sca_feature_enabled", return_value=False):
        yield


@pytest.fixture
def writes() -> Generator[dict[str, MagicMock], None, None]:
    """Mocks all operations modifying target issues"""
    names = ("do_transition", "add_comment", "set_tags", "delete_comment")
    patchers = {name: patch.object(Issue, name, return_value=True) for name in names}
    patchers["get_tags"] = patch.object(Issue, "get_tags", return_value=["security"])
    yield {name: patcher.start() for name, patcher in patchers.items()}
    patch.stopall()


def _endpoint(version: tuple[int, int, int] = (2026, 5, 0), cloud: bool = False) -> MagicMock:
    """Returns a fake platform with a real API manager"""
    endpoint = MagicMock()
    endpoint.local_url = f"http://fake-{next(_IDS)}"
    endpoint.organization = "some-org" if cloud else None
    endpoint.is_sonarcloud.return_value = cloud
    endpoint.is_mqr_mode.return_value = False
    endpoint.version.return_value = (0, 0, 0) if cloud else version
    endpoint.edition.return_value = c.SC if cloud else c.EE
    endpoint.api = ApiManager(endpoint)
    return endpoint


def _payload(project: str, file: str, line: int, **kwargs: Any) -> dict[str, Any]:
    """Returns the search payload of a finding"""
    return {
        "key": f"KEY-{next(_IDS)}",
        "project": project,
        "component": f"{project}:{file}",
        "line": line,
        "branch": "main",
        "message": "msg",
        "status": "OPEN",
        "creationDate": _DATE,
        "updateDate": _LATER,
    } | kwargs


def _hotspot(
    resolution: Optional[str] = "SAFE", file: str = "src/file.py", line: int = 10, comments: Optional[list[str]] = None, changed: bool = True
) -> Hotspot:
    """Returns a source hotspot, reviewed with the given resolution"""
    status = "REVIEWED" if resolution else "TO_REVIEW"
    data = _payload(SOURCE, file, line, ruleKey="python:S4502", status=status, resolution=resolution)
    diffs = [{"key": "status", "newValue": status, "oldValue": "TO_REVIEW"}, {"key": "resolution", "newValue": resolution or ""}]
    details = {
        "project": {"key": SOURCE, "branch": "main"},
        "component": {"path": file},
        "rule": {"key": "python:S4502"},
        "changelog": [{"creationDate": _LATER, "user": "john", "diffs": diffs}] if changed else [],
        "comment": [{"key": f"C-{next(_IDS)}", "createdAt": _LATER, "markdown": text, "login": "john"} for text in comments or []],
    }
    with patch.object(Hotspot, "get", return_value=MagicMock(text=json.dumps(details))):
        return Hotspot(_endpoint((2025, 4, 0)), data)


def _issue(file: str = "src/file.py", line: int = 10, changes: Optional[list[str]] = None, **kwargs: Any) -> Issue:
    """Returns a target issue, with manual changes at the given dates"""
    issue = Issue(_endpoint(), _payload(TARGET, file, line, **({"rule": "python:S4502"} | kwargs)))
    issue._changelog = {d: Changelog({"creationDate": d, "diffs": [{"key": "issueStatus", "newValue": "OPEN"}]}, issue) for d in changes or []}
    return issue


def _sync(
    hotspots: list[Hotspot], issues: list[Issue], endpoint: Optional[MagicMock] = None, bidirectional: bool = False
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Syncs source hotspots into a target having only issues"""
    source, target = MagicMock(), MagicMock()
    source.project.key, target.project.key = SOURCE, TARGET
    target.endpoint = endpoint or _endpoint()
    source.get_issues.return_value, target.get_issues.return_value = {}, {i.key: i for i in issues}
    source.get_hotspots.return_value, target.get_hotspots.return_value = {h.key: h for h in hotspots}, {}
    settings = {
        syncer.SYNC_ADD_LINK: True,
        syncer.SYNC_SERVICE_ACCOUNT: "syncer",
        syncer.SYNC_SINCE_DATE: None,
        syncer.SYNC_THREADS: 1,
        syncer.SYNC_TAG: "synchronized",
        syncer.SYNC_BIDIRECTIONAL: bidirectional,
    }
    return syncer.sync_objects(source, target, sync_settings=settings)


@pytest.mark.parametrize(
    ("resolution", "transitions"),
    [("SAFE", ["falsepositive"]), ("FIXED", ["accept"]), ("ACKNOWLEDGED", [])],
)
def test_sync_hotspot_to_issue(writes: dict[str, MagicMock], resolution: str, transitions: list[str]) -> None:
    """The review of a hotspot is applied to the issue of same rule, file and line"""
    hotspot = _hotspot(resolution, comments=["looks fine"])
    issue = _issue()
    report, counters = _sync([hotspot], [issue, _issue(line=11), _issue(file="src/other.py"), _issue(rule="python:S1")])
    assert counters["hotspots_nb_synced_to_issues"] == 1
    assert [(r["syncType"], r["syncStatus"], r["targetFindingKey"]) for r in report] == [("hotspotToIssue", "synchronized", issue.key)]
    assert [call.args[0] for call in writes["do_transition"].call_args_list] == transitions
    comments = [call.args[0] for call in writes["add_comment"].call_args_list]
    assert comments[0].startswith("john on 2025-06-01") and comments[0].endswith("looks fine")
    assert comments[1].startswith("Automatically synchronized from [this original hotspot](")
    writes["set_tags"].assert_called_once_with(["security", "synchronized"])


@pytest.mark.parametrize(
    ("issues", "counter", "message"),
    [
        ([{"line": 12}], "hotspots_nb_no_match", "Source hotspot has no match in target project"),
        ([{"status": "CLOSED"}], "hotspots_nb_no_match", "Source hotspot has no match in target project"),
        ([{}, {}], "hotspots_nb_multiple_matches", "Multiple matching issues"),
        ([{"changes": ["2025-07-01T10:00:00+0000"]}], "hotspots_nb_tgt_has_changelog", "Target issue already has a changelog"),
    ],
)
def test_hotspot_not_synced(writes: dict[str, MagicMock], issues: list[dict[str, Any]], counter: str, message: str) -> None:
    """Hotspots without a single matching and unmodified issue are not synchronized"""
    report, counters = _sync([_hotspot()], [_issue(**kwargs) for kwargs in issues])
    assert counters[counter] == 1
    assert counters["hotspots_nb_synced_to_issues"] == 0
    assert report[0]["syncMessage"] == message
    assert "syncType" not in report[0]
    writes["do_transition"].assert_not_called()
    writes["add_comment"].assert_not_called()


def test_failed_transition(writes: dict[str, MagicMock]) -> None:
    """A hotspot whose review can't be applied is not reported as synchronized"""
    writes["do_transition"].return_value = False
    report, counters = _sync([_hotspot()], [_issue()])
    assert (counters["hotspots_nb_failed"], counters["hotspots_nb_synced_to_issues"]) == (1, 0)
    assert report[0]["syncStatus"] == "unsynchronized"
    writes["add_comment"].assert_not_called()


def test_resolved_issue_is_reopened_before_transition(writes: dict[str, MagicMock]) -> None:
    """An issue resolved differently before the hotspot review is re-opened first"""
    issue = _issue(changes=["2025-02-01T10:00:00+0000"], status="RESOLVED", resolution="WONTFIX")
    _sync([_hotspot("SAFE")], [issue])
    assert [call.args[0] for call in writes["do_transition"].call_args_list] == ["reopen", "falsepositive"]


def test_comment_only_hotspot(writes: dict[str, MagicMock]) -> None:
    """Comments of a hotspot still to review are synchronized without changing the issue status"""
    _, counters = _sync([_hotspot(None, comments=["to check"], changed=False)], [_issue()])
    assert counters["hotspots_nb_synced_to_issues"] == 1
    writes["do_transition"].assert_not_called()
    assert writes["add_comment"].call_count == 2


@pytest.mark.parametrize(
    ("endpoint", "bidirectional"),
    [(_endpoint((2026, 4, 0)), False), (_endpoint((2026, 5, 0)), True)],
)
def test_no_search_in_issues(writes: dict[str, MagicMock], endpoint: MagicMock, bidirectional: bool) -> None:
    """Hotspots are not searched in issues of platforms with hotspots, nor in bidirectional sync"""
    _, counters = _sync([_hotspot()], [_issue()], endpoint=endpoint, bidirectional=bidirectional)
    assert "hotspots_nb_synced_to_issues" not in counters
    writes["do_transition"].assert_not_called()


@pytest.mark.parametrize(
    ("version", "cloud", "expected"),
    [((9, 9, 0), False, False), ((2026, 4, 0), False, False), ((2026, 5, 0), False, True), ((2027, 1, 0), False, True), ((0, 0, 0), True, True)],
)
def test_hotspots_are_issues(version: tuple[int, int, int], cloud: bool, expected: bool) -> None:
    """Hotspots are deprecated on SonarQube Server 2026.5 and higher, and on SonarQube Cloud"""
    assert hotspot_to_issue.hotspots_are_issues(_endpoint(version, cloud)) is expected


def test_match_of_module_component(writes: dict[str, MagicMock]) -> None:
    """Module keys of hotspot components are ignored"""
    assert hotspot_to_issue.IssueIndex([issue := _issue()]).search(_hotspot(file="module:src/file.py")) == [issue]


def test_already_up_to_date(writes: dict[str, MagicMock]) -> None:
    """A hotspot with nothing to apply is not counted as synchronized with an issue"""
    report, counters = _sync([_hotspot("ACKNOWLEDGED")], [_issue()])
    assert (counters["hotspots_nb_no_change"], counters["hotspots_nb_synced_to_issues"]) == (1, 0)
    assert report[0]["syncMessage"] == "Target issue is already up to date"
    writes["add_comment"].assert_not_called()
    writes["set_tags"].assert_not_called()


def test_failed_transition_restores_previous_state(writes: dict[str, MagicMock]) -> None:
    """If the new state can't be set after re-opening, the previous state of the issue is restored"""
    writes["do_transition"].side_effect = [True, False, True]
    issue = _issue(changes=["2025-02-01T10:00:00+0000"], status="RESOLVED", resolution="WONTFIX")
    _, counters = _sync([_hotspot("SAFE")], [issue])
    assert counters["hotspots_nb_failed"] == 1
    assert [call.args[0] for call in writes["do_transition"].call_args_list] == ["reopen", "falsepositive", "accept"]


def test_issue_matched_by_a_single_hotspot(writes: dict[str, MagicMock]) -> None:
    """An issue is only applied the review of one hotspot"""
    report, counters = _sync([_hotspot(), _hotspot()], [_issue()])
    assert (counters["hotspots_nb_synced_to_issues"], counters["hotspots_nb_multiple_matches"]) == (1, 1)
    assert sorted(r["syncStatus"] for r in report) == ["synchronized", "unsynchronized"]


@pytest.mark.parametrize(
    ("component", "path"),
    [
        ("proj:src/a.py", "src/a.py"),
        ("proj:mod:src/a.py", "src/a.py"),
        ("proj:a:b.py", "a:b.py"),
        ("proj:src/a:b.py", "src/a:b.py"),
        ("a.py", "a.py"),
    ],
)
def test_file_path(component: str, path: str) -> None:
    """Project and module keys are stripped from component keys, not colons of file names"""
    assert hotspot_to_issue._file_path(component) == path  # noqa: SLF001
