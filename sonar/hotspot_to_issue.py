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
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See the GNU
# Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this program; if not, write to the Free Software Foundation,
# Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.
#

"""Synchronization of hotspots into the corresponding issues of platforms where hotspots are deprecated

The matching algorithm and the review status mapping are those of https://github.com/SonarSource/sonar-migration-tool
"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Optional

import sonar.logging as log
import sonar.util.constants as c

if TYPE_CHECKING:
    from datetime import datetime

    from sonar.hotspots import Hotspot
    from sonar.issues import Issue
    from sonar.platform import Platform

_OPEN = "OPEN"
_ACCEPTED = "ACCEPTED"
_FALSE_POSITIVE = "FALSE_POSITIVE"


def hotspots_are_issues(endpoint: Platform) -> bool:
    """Returns whether hotspots are deprecated in favor of issues on a platform"""
    return endpoint.is_sonarcloud() or endpoint.version() >= c.HOTSPOTS_DEPRECATION_VERSION


def _file_path(component: Optional[str]) -> str:
    """Returns the file path of a component key, stripped from its project key and legacy module keys

    Module keys are only stripped when what follows still looks like a path, so that a file name containing ':' is kept
    """
    prefix, sep, path = (component or "").partition(":")
    if not sep:
        return prefix
    while ":" in path:
        prefix, remainder = path.split(":", 1)
        if "/" in prefix or "/" not in remainder:
            break
        path = remainder
    return path


class IssueIndex:
    """Index of the open issues of a target, to find the issue corresponding to a hotspot (same rule, file and line)

    It is thread safe: an issue can be claimed by a single hotspot
    """

    def __init__(self, issues: list[Issue]) -> None:
        """Indexes the non closed issues by rule, line and file path"""
        self._index: dict[tuple[str, int, str], list[Issue]] = {}
        self._claimed: set[str] = set()
        self._lock = threading.Lock()
        for issue in issues:
            if not issue.is_closed() and issue.rule and issue.line:
                self._index.setdefault((issue.rule, issue.line, _file_path(issue.component)), []).append(issue)

    def search(self, hotspot: Hotspot) -> list[Issue]:
        """Returns the issues that correspond to a hotspot: same rule, same file and same line
        The hotspot can only be synchronized when exactly one issue is returned
        """
        path = _file_path(hotspot.component)
        if not path or not hotspot.rule or not hotspot.line or hotspot.line <= 0:
            log.debug("%s has no rule, file or line, it can't be matched with an issue", hotspot)
            return []
        return self._index.get((hotspot.rule, hotspot.line, path), [])

    def claim(self, issue: Issue) -> bool:
        """Claims an issue for a hotspot, returns False if another hotspot already claimed it"""
        with self._lock:
            if issue.key in self._claimed:
                return False
            self._claimed.add(issue.key)
            return True


def is_modified_more_recently(issue: Issue, hotspot: Hotspot) -> bool:
    """Returns whether an issue has manual changes more recent than those of the hotspot"""
    issue_change: Optional[datetime] = issue.last_changelog_date()
    if issue_change is None:
        return False
    hotspot_change = hotspot.last_changelog_date()
    return hotspot_change is None or issue_change >= hotspot_change


def _issue_state(issue: Issue) -> str:
    """Returns the review state of an issue, among OPEN, ACCEPTED and FALSE_POSITIVE"""
    if issue.is_false_positive() or issue.sq_json.get("issueStatus") == _FALSE_POSITIVE:
        return _FALSE_POSITIVE
    if issue.is_accepted() or issue.is_wont_fix() or issue.sq_json.get("issueStatus") == _ACCEPTED:
        return _ACCEPTED
    return _OPEN


def target_issue_state(hotspot: Hotspot) -> Optional[str]:
    """Returns the issue state corresponding to a hotspot review state, None if the issue state must not be changed"""
    if hotspot.status != "REVIEWED":
        return _OPEN
    if hotspot.resolution == "SAFE":
        return _FALSE_POSITIVE
    if hotspot.resolution == "ACKNOWLEDGED":
        return None
    return _ACCEPTED


def apply_review_state(hotspot: Hotspot, issue: Issue) -> Optional[bool]:
    """Applies the review state of a hotspot to an issue, if the hotspot was reviewed after the last change of the issue

    :return: True if the issue state was changed, False if changing it failed, None if there was nothing to change
    """
    events = hotspot.changelog(after=issue.last_changelog_date())
    if not any(diff.get("key") in ("status", "resolution") for event in events.values() for diff in event.sq_json["diffs"]):
        return None
    wanted, current = target_issue_state(hotspot), _issue_state(issue)
    if wanted is None or wanted == current:
        return None
    log.info("Changing %s from %s to %s, as per review of %s", issue, current, wanted, hotspot)
    if current != _OPEN and not issue.reopen():
        return False
    if _set_state(issue, wanted):
        return True
    if current != _OPEN:
        log.warning("Could not change %s to %s, restoring its previous state %s", issue, wanted, current)
        if not _set_state(issue, current):
            log.error("Could not restore the previous state of %s, it is left open", issue)
    return False


def _set_state(issue: Issue, state: str) -> bool:
    """Sets the state of an open issue, returns whether it succeeded"""
    if state == _FALSE_POSITIVE:
        return issue.mark_as_false_positive()
    if state == _ACCEPTED:
        return issue.accept()
    return True
