#!/usr/bin/env python3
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

"""projects_cli tests"""

from collections.abc import Generator
import json
import csv
import pytest
from datetime import datetime, timedelta, timezone
from sonar import projects
from sonar import errcodes
import utilities as tutil
from cli import options as opt
from cli import findings_export, projects_cli as proj_cli, measures_export, housekeeper, loc, rules_cli
from cli import audit, config
import sonar.utilities as sutil


CLIS_DATA = [
    ["findings_export.py", findings_export.main, ""],
    ["measures_export.py", measures_export.main, ""],
    ["config.py", config.main, f"--{opt.EXPORT}"],
    ["audit.py", audit.main, ""],
    ["housekeeper.py", housekeeper.main, ""],
    ["loc.py", loc.main, ""],
    ["rules_cli.py", rules_cli.main, ""],
]


@pytest.mark.live_only  # needs applications, portfolios, SIF, permissions or update center data not faked yet (#2523)
def test_import(json_file: Generator[str]) -> None:
    """test_import"""
    cmd = f"projects_cli.py {tutil.SQS_OPTS} --{opt.EXPORT} --{opt.REPORT_FILE} {json_file} --{opt.KEY_REGEXP} {tutil.PROJECT_1}"
    assert tutil.run_cmd(proj_cli.main, cmd) == errcodes.OK

    if tutil.SQ.version() == tutil.TEST_SQ.version():
        assert proj_cli.__import_projects(tutil.TEST_SQ, file=json_file) is None

        with open(json_file, encoding="utf-8") as fd:
            data = json.load(fd)
        data["projects"][0]["key"] = "TEMP-IMPORT_PROJECT-KEY"
        with open(json_file, "w", encoding="utf-8") as fd:
            print(json.dumps(data), file=fd)
        assert proj_cli.__import_projects(tutil.TEST_SQ, file=json_file) is None
        proj = projects.Project.get_object(tutil.TEST_SQ, "TEMP-IMPORT_PROJECT-KEY")
        proj.delete()

    # Mess up the JSON file and retry import
    with open(json_file, encoding="utf-8") as fd:
        data = fd.read()
    data += "]"
    with open(json_file, "w", encoding="utf-8") as fd:
        print(data, file=fd)
    with pytest.raises(opt.ArgumentsError):
        proj_cli.__import_projects(tutil.TEST_SQ, file=json_file)


def test_bad_org(json_file: Generator[str]):
    """Test that passing a wrong org to any CLI tool fails fast"""
    __NON_EXISTING_ORG = "letsfindsomethngimpossible"
    org_opts = f"{tutil.SQS_OPTS} --{opt.ORG} {__NON_EXISTING_ORG} --{opt.REPORT_FILE} {json_file}"
    for cli_data in CLIS_DATA:
        pyfile, func, extra_args = cli_data
        cmd = f"{pyfile} {org_opts} {extra_args}"
        errcode = errcodes.NO_SUCH_ORG if tutil.SQ.is_sonarcloud() else errcodes.ARGS_ERROR
        assert tutil.run_cmd(func, cmd) == errcode


def test_bad_arg():
    """Test that passing a wrong argument to any CLI tool fails fast"""
    for cli_data in CLIS_DATA:
        pyfile, func, extra_args = cli_data
        cmd = f"{pyfile} {tutil.SQS_OPTS} {extra_args} -Q something"
        assert tutil.run_cmd(func, cmd) == errcodes.ARGS_ERROR


def test_bad_project_key(json_file: Generator[str]):
    """Test that passing a wrong argument to any CLI tool fails fast"""
    for cli_data in CLIS_DATA:
        pyfile, func, extra_args = cli_data
        cmd = f"{pyfile} {tutil.SQS_OPTS} {extra_args} --{opt.REPORT_FILE} {json_file} --{opt.KEY_REGEXP} non-existing-project"
        if pyfile in ("audit.py", "housekeeper.py", "rules_cli.py"):
            continue  # Audit does not only audit projects, housekeeper has no project selection
        if pyfile != "findings_sync.py":
            assert tutil.run_cmd(func, cmd) == errcodes.WRONG_SEARCH_CRITERIA
            continue


@pytest.mark.live_only  # needs applications, portfolios, SIF, permissions or update center data not faked yet (#2523)
def test_analyzed_after(csv_file: Generator[str]) -> None:
    """test_analyzed_after"""
    cutoff = (datetime.now(timezone.utc) - timedelta(days=30)).date()
    cmd = f"sonar-measures-export {tutil.SQS_OPTS} -{opt.REPORT_FILE_SHORT} {csv_file}"
    assert tutil.run_cmd(measures_export.main, cmd) == errcodes.OK
    nbr_lines = tutil.csv_nbr_lines(csv_file)
    cmd = f"sonar-measures-export {tutil.SQS_OPTS} -{opt.REPORT_FILE_SHORT} {csv_file} --{opt.ANALYZED_AFTER} {cutoff.strftime(sutil.SQ_DATE_FORMAT)}"
    assert tutil.run_cmd(measures_export.main, cmd) == errcodes.OK
    assert tutil.csv_nbr_lines(csv_file) < nbr_lines
    last_ana_col = 2
    with open(csv_file, encoding="utf-8") as fd:
        next(reader := csv.reader(fd))
        for row in reader:
            assert datetime.strptime(row[last_ana_col], sutil.SQ_DATETIME_FORMAT).date() >= cutoff
