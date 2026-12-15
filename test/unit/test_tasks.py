#!/usr/bin/env python3
#
# sonar-tools tests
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

"""Test of the tasks module and class"""

import pathlib

import jprops
import pytest

import utilities as tutil
from sonar import tasks
from sonar.util import misc as util
import credentials


def test_task() -> None:
    """test_task"""
    task = tasks.Task.search_last(tutil.SQ, component=tutil.LIVE_PROJECT, type="REPORT")
    assert task is not None
    assert task.url() == f"{tutil.SQ.external_url}/project/background_tasks?id={tutil.LIVE_PROJECT}"
    assert task.sq_json is not None
    if tutil.SQ.version() >= (10, 0, 0):
        assert len(task.id()) == 36
    else:
        assert len(task.id()) == 20
    assert task.status() == tasks.SUCCESS
    assert 100 <= task.execution_time() <= 100000
    assert task.submitter() == credentials.ADMIN_USER
    assert task.warning_count() > 0
    assert task.error_message() is None


def test_audit() -> None:
    """test_audit"""
    task = tasks.Task.search_last(tutil.SQ, component=tutil.LIVE_PROJECT, type="REPORT")
    settings = {
        "audit.projects.suspiciousExclusionsPatterns": "\\*\\*/[^\\/]+/\\*\\*, \\*\\*/\\*[\\.\\w]*, \\*\\*/\\*, \\*\\*/\\*\\.(java|jav|cs|csx|py|php|js|ts|sql|html|css|cpp|c|h|hpp)\\*?",
        "audit.projects.suspiciousExclusionsExceptions": "\\*\\*/(__pycache__|libs|lib|vendor|node_modules)/\\*\\*",
    }
    assert len(task.audit(settings)) > 0
    settings["audit.project.scm.disabled"] = False
    settings["audit.projects.analysisWarnings"] = False
    settings["audit.projects.failedTasks"] = False
    assert len(task.audit(settings)) > 0
    settings["audit.projects.exclusions"] = False
    assert len(task.audit(settings)) == 0


def test_no_scanner_context() -> None:
    """test_no_scanner_context"""
    tutil.start_logging()
    task = tasks.Task.search_last(tutil.SQ, component="no-scm", type="REPORT")
    if not task:
        return
    if tutil.SQ.version() >= (10, 0, 0):
        assert task.scanner_context() is None
    settings = {}
    task.audit(settings)


# Test does not work - You can't request branch master when scan happened without the branch spec
# def test_search_branch() -> None:
#     """test_search_branch"""
#     logging.set_logger(tutil.TEST_LOGFILE)
#     logging.set_debug_level("DEBUG")
#     assert tasks.Task.search_last(tutil.SQ, component_key=tutil.LIVE_PROJECT, branch="master") is not None
#     assert tasks.Task.search_last(tutil.SQ, component_key=tutil.LIVE_PROJECT, branch="comma,branch") is None


def _load_suspicious_exclusions_settings() -> tuple[list[str], list[str]]:
    """Loads the default suspicious exclusions patterns and exceptions the way sonar-audit does"""
    with open(pathlib.Path(tasks.__file__).parent.parent / "cli" / "sonar-audit.properties", encoding="utf-8") as fp:
        props = jprops.load_properties(fp)
    return (
        util.csv_to_list(props["audit.projects.suspiciousExclusionsPatterns"]),
        util.csv_to_list(props["audit.projects.suspiciousExclusionsExceptions"]),
    )


@pytest.mark.parametrize(
    ("pattern", "expected"),
    [
        ("**/*", 1),
        ("**/*.", 1),
        ("**/*.py", 1),
        ("**/*.java", 1),
        ("**/*.js*", 1),
        ("**/foo/**", 1),
        ("**/*.exe", 0),
        ("**/*.bin", 0),
        ("**/*.pyc", 0),
        ("**/*.png", 0),
        ("**/node_modules/**", 0),
        ("**/__pycache__/**", 0),
        ("src/generated/Foo.java", 0),
    ],
)
def test_suspicious_exclusions_default_patterns(pattern: str, expected: int) -> None:
    """Default suspicious exclusions patterns flag only overly broad exclusions, not binary file extensions"""
    susp, exceptions = _load_suspicious_exclusions_settings()
    task = object.__new__(tasks.Task)
    task.concerned_object = "dummy-project"
    problems = task._Task__audit_exclusions(pattern, susp, exceptions)  # noqa: SLF001  # pylint: disable=protected-access
    assert len(problems) == expected, f"Pattern '{pattern}'"
