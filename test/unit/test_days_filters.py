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

"""Offline tests of the --lastAnalysisDays and --lastChangeDays options (issue #2484)"""

import json
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from unittest.mock import MagicMock, patch

import pytest

import cli.options as opt
import sonar.utilities as sutil
from cli import findings_export, findings_sync


_TOKEN = "squ_" + "0123456789" * 4


def _parse(*args: str) -> dict[str, object]:
    """Parses the arguments of a tool selecting components by their last analysis"""
    parser = opt.add_analyzed_after_arg(opt.set_common_args("test"))
    argv = ["test", "-u", "http://localhost:9000", "-t", _TOKEN, "--skipVersionCheck", *args]
    with patch.object(sys, "argv", argv):
        return vars(opt.parse_and_check(parser=parser, logger_name="test"))


def _is_days_ago(date: Optional[datetime], days: int) -> bool:
    """Returns whether a date is the given number of days before now, give or take a minute"""
    return abs(sutil.days_ago(days) - date) < timedelta(minutes=1)


def test_days_ago() -> None:
    """The date computed from a number of days is timezone aware"""
    assert sutil.days_ago(3).tzinfo is not None
    assert abs(datetime.now().astimezone() - sutil.days_ago(3) - timedelta(days=3)) < timedelta(minutes=1)


def test_last_analysis_days() -> None:
    """--lastAnalysisDays defines the date after which projects must have been analyzed"""
    assert _is_days_ago(_parse(f"--{opt.LAST_ANALYSIS_DAYS}", "10")[opt.ANALYZED_AFTER], 10)
    assert _parse()[opt.ANALYZED_AFTER] is None


@pytest.mark.parametrize("value", ["0", "-1"])
def test_wrong_number_of_days(value: str) -> None:
    """The number of days must be strictly positive"""
    with pytest.raises(opt.ArgumentsError):
        _parse(f"--{opt.LAST_ANALYSIS_DAYS}", value)


@pytest.mark.parametrize("args", [("--lastAnalysisDays", "abc"), ("--lastAnalysisDays", "1", "--analyzedAfter", "2026-01-01")])
def test_invalid_arguments(args: tuple[str, ...]) -> None:
    """The number of days must be an integer, and is exclusive of --analyzedAfter"""
    with pytest.raises(SystemExit):
        _parse(*args)


def test_filter_findings_by_last_change() -> None:
    """Only findings modified in the last days are kept"""
    recent, old, unknown = (MagicMock(modification_date=d) for d in (sutil.days_ago(1), sutil.days_ago(20), None))
    all_findings = {"recent": recent, "old": old, "unknown": unknown}
    assert findings_export.filter_by_last_change(all_findings, sutil.days_ago(10)) == {"recent": recent}
    assert findings_export.filter_by_last_change(all_findings, None) == all_findings


def test_findings_export_option() -> None:
    """sonar-findings-export accepts --lastChangeDays"""
    argv = ["test", "-u", "http://localhost:9000", "-t", _TOKEN, "--skipVersionCheck", f"--{opt.LAST_CHANGE_DAYS}", "5"]
    with patch.object(sys, "argv", argv):
        assert vars(findings_export.parse_args("test"))[opt.LAST_CHANGE_DAYS] == 5


@pytest.mark.parametrize(
    ("args", "days"),
    [((f"--{opt.LAST_CHANGE_DAYS}", "7"), 7), ((), None)],
)
def test_findings_sync_since_date(args: tuple[str, ...], days: Optional[int]) -> None:
    """sonar-findings-sync --lastChangeDays defines the date since which changes are synchronized"""
    argv = ["test", "-u", "http://localhost:9000", "-t", _TOKEN, "--skipVersionCheck", "-k", "key", *args]
    with patch.object(sys, "argv", argv):
        since = findings_sync.__dict__["__since_date"](**vars(findings_sync.__dict__["__parse_args"]("test")))
    assert since is None if days is None else _is_days_ago(since, days)


def test_store_findings_filters_by_last_change(tmp_path: Path) -> None:
    """The exported findings are only those modified in the last days"""
    recent = MagicMock(modification_date=sutil.days_ago(1))
    recent.to_json.return_value = {"key": "recent"}
    old = MagicMock(modification_date=sutil.days_ago(20))
    old.to_json.return_value = {"key": "old"}
    report = tmp_path / "findings.json"
    params = {opt.REPORT_FILE: str(report), opt.FORMAT: "json", opt.WITH_URL: False, opt.LAST_CHANGE_DAYS: 10}
    with patch.object(findings_export, "get_component_findings", return_value={"recent": recent, "old": old}):
        assert findings_export.store_findings([MagicMock()], endpoint=MagicMock(), params=params) == 1
    assert json.loads(report.read_text(encoding="utf-8")) == [{"key": "recent"}]
