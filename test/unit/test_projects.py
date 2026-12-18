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

"""projects tests"""

import os
from collections.abc import Generator
import pytest

from sonar import projects, exceptions, qualityprofiles, qualitygates
from sonar.projects import Project
from sonar.util import conf_mgr
import sonar.util.constants as c
from sonar.util import project_helper as phelp
import utilities as tutil
import credentials as creds


def test_get_object(get_test_project: Generator[Project]) -> None:
    """test_get_object"""
    proj = get_test_project
    assert str(proj).startswith(f"project '{tutil.TEMP_KEY}-project")
    with pytest.raises(exceptions.ObjectNotFound):
        Project.get_object(endpoint=tutil.SQ, key=tutil.NON_EXISTING_KEY)


def test_get_list() -> None:
    """test_get_list"""
    proj_list = projects.Project.search(tutil.SQ)
    assert len(proj_list) > creds.NBR_PROJECTS
    assert tutil.LIVE_PROJECT in proj_list


def test_refresh(get_test_project: Generator[Project]) -> None:
    """test_refresh"""
    proj: Project = get_test_project
    proj.refresh()
    proj.delete()
    with pytest.raises(exceptions.ObjectNotFound):
        proj.refresh()


def test_create_delete() -> None:
    """test_create_delete"""
    proj = Project.create(endpoint=tutil.SQ, key=f"{tutil.TEMP_KEY}-project-{os.getpid()}", name="temp-project")
    assert proj.key == f"{tutil.TEMP_KEY}-project-{os.getpid()}"
    assert proj.main_branch_name() == "main"
    if tutil.SQ.edition() != c.CE:
        assert proj.main_branch().name == "main"
        proj.rename_main_branch("foobar")
        assert proj.main_branch().name == "foobar"
    else:
        with pytest.raises(exceptions.UnsupportedOperation):
            proj.main_branch()

    assert proj.delete()
    with pytest.raises(exceptions.ObjectNotFound):
        proj.refresh()


def test_audit() -> None:
    """test_audit"""
    settings = {k: False for k, v in conf_mgr.load(f"cli{os.sep}sonar-audit.properties").items() if isinstance(v, bool)}
    settings["audit.projects"] = True
    for p in (
        "minLocPerAcceptedIssue",
        "minLocPerFalsePositiveIssue",
        "maxLastAnalysisAge",
        "branches.maxLastAnalysisAge",
        "pullRequests.maxLastAnalysisAge",
        "maxNewCodeLines",
    ):
        settings[f"audit.projects.{p}"] = 0
    assert len(projects.audit(tutil.SQ, settings)) == 0
    proj: Project = Project.get_object(endpoint=tutil.SQ, key=tutil.LIVE_PROJECT)
    settings["audit.projects.utilityLocs"] = True
    assert len(proj.audit_languages(audit_settings=settings)) == 0
    settings["audit.mode"] = "housekeeper"
    assert len(proj.audit_languages(audit_settings=settings)) == 0


def test_audit_disabled() -> None:
    """test_audit_disabled"""
    assert len(projects.audit(tutil.SQ, {"audit.projects": False})) == 0


@pytest.mark.live_only  # needs analysis revision data, not faked yet
def test_revision() -> None:
    """test_revision"""
    proj = Project.get_object(endpoint=tutil.SQ, key=tutil.LIVE_PROJECT)
    assert len(proj.revision()) > 8


@pytest.mark.live_only  # needs the project_dump API, not faked yet
def test_export_async() -> None:
    """test_export_async"""
    proj = Project.get_object(endpoint=tutil.SQ, key=tutil.LIVE_PROJECT)
    assert proj.export_zip(asynchronous=True) == ("ASYNC_SUCCESS", None)


@pytest.mark.live_only  # needs the project_dump API, not faked yet
def test_export_sync() -> None:
    """test_export_sync"""
    proj = Project.get_object(endpoint=tutil.SQ, key=tutil.LIVE_PROJECT)
    (res, _) = proj.export_zip(asynchronous=False, timeout=20)
    assert res == "SUCCESS"


@pytest.mark.live_only  # needs the project_dump API, not faked yet
def test_import_async() -> None:
    """test_import_async"""
    proj = Project.get_object(endpoint=tutil.SQ, key=tutil.PROJECT_1)
    if tutil.SQ.edition() == c.CE:
        with pytest.raises(exceptions.UnsupportedOperation):
            proj.import_zip(asynchronous=True)
    else:
        assert proj.import_zip(asynchronous=True) == "ASYNC_SUCCESS"


def test_import_sync() -> None:
    """test_import_sync"""
    proj = Project.get_object(endpoint=tutil.SQ, key=tutil.PROJECT_1)
    if tutil.SQ.edition() == c.CE:
        with pytest.raises(exceptions.UnsupportedOperation):
            proj.import_zip(asynchronous=False)
    else:
        assert proj.import_zip(asynchronous=False).startswith("FAILED")


@pytest.mark.live_only  # needs the project_dump API, not faked yet
def test_import_no_zip(get_test_project: Generator[Project]) -> None:
    """test_import_no_zip"""
    if tutil.SQ.edition() == c.CE:
        pytest.skip("No zip import in Community Build")
    assert get_test_project.import_zip(asynchronous=False) == "FAILED/ZIP_MISSING"
    get_test_project.key = "non-existing"
    with pytest.raises(exceptions.ObjectNotFound):
        get_test_project.import_zip(asynchronous=False)


def test_monorepo() -> None:
    """test_monorepo"""
    proj = Project.get_object(endpoint=tutil.SQ, key=tutil.LIVE_PROJECT)
    assert not proj.is_part_of_monorepo()
    proj = Project.get_object(endpoint=tutil.SQ, key=tutil.PROJECT_1)
    assert not proj.is_part_of_monorepo()


@pytest.mark.live_only  # needs the issues API (#2514), not faked yet
def test_get_findings() -> None:
    """test_get_findings"""
    proj = Project.get_object(endpoint=tutil.SQ, key=tutil.LIVE_PROJECT)
    if tutil.SQ.edition() in (c.CE, c.DE, c.SC):
        with pytest.raises(exceptions.UnsupportedOperation):
            proj.get_findings(branch="non-existing-branch")
        return

    with pytest.raises(exceptions.ObjectNotFound):
        proj.get_findings(branch="non-existing-branch")
    assert len(proj.get_findings(branch="develop")) > 0
    with pytest.raises(exceptions.ObjectNotFound):
        proj.get_findings(pullRequest=1)
    findings = [f for f in proj.get_findings(pullRequest=5).values() if f.status != "CLOSED"]
    assert len(findings) == 0


@pytest.mark.live_only  # needs the issues API (#2514), not faked yet
def test_count_third_party_issues() -> None:
    """test_count_third_party_issues"""
    proj = Project.get_object(endpoint=tutil.SQ, key="creedengo-issues")
    filters = {}
    if tutil.SQ.edition() != c.CE:
        filters = {"branch": "develop"}
    if tutil.SQ.version() >= (10, 0, 0):
        assert sum(proj.count_third_party_issues(**filters).values()) > 100
    if tutil.SQ.edition() != c.CE:
        assert len(proj.count_third_party_issues(branch="non-existing-branch")) == 0


def test_webhooks() -> None:
    """test_webhooks"""
    proj = Project.get_object(endpoint=tutil.SQ, key=tutil.LIVE_PROJECT)
    assert len(proj.webhooks()) == 0


@pytest.mark.live_only  # needs the analyses history data, not faked yet
def test_versions() -> None:
    """test_versions"""
    proj = Project.get_object(endpoint=tutil.SQ, key=tutil.LIVE_PROJECT)
    vers = proj.get_versions()
    v_list = list(vers.keys())
    assert len(v_list) > 10
    for v in "3.9", "2.11", "2.9", "v1.13":
        assert v in v_list
    if proj.endpoint.version() >= (2025, 1, 0):
        for v in "3.1", "3.4", "3.7":
            assert v in v_list


def test_count() -> None:
    """test_count"""
    assert Project.count(tutil.SQ) > 30


def test_export() -> None:
    """test_export"""
    json_exp = projects.export(endpoint=tutil.SQ, export_settings={})
    list_exp = phelp.convert_projects_json(json_exp)
    assert len(json_exp) > 0
    assert isinstance(json_exp, dict)
    assert isinstance(list_exp, list)
    assert len(json_exp) == len(list_exp)


def test_already_exists() -> None:
    """test_already_exists"""
    with pytest.raises(exceptions.ObjectAlreadyExists):
        Project.create(endpoint=tutil.SQ, key=tutil.EXISTING_PROJECT, name="name")


def test_exists() -> None:
    assert Project.exists(endpoint=tutil.SQ, key=tutil.LIVE_PROJECT)
    assert not Project.exists(endpoint=tutil.SQ, key="non-existing")


@pytest.mark.live_only  # needs a DevOps-bound demo project, not faked yet
def test_binding() -> None:
    """test_binding"""
    if tutil.SQ.edition() == c.CE:
        pytest.skip("Bindings unsupported in SonarQube Community Edition")
    proj = Project.get_object(tutil.SQ, "demo:github-actions-maven")
    assert proj.has_binding()
    assert proj.binding() is not None
    assert proj.binding_key().startswith("github:::okorach/demo-actions-maven")
    proj = Project.get_object(tutil.SQ, tutil.LIVE_PROJECT)
    assert not proj.has_binding()
    assert proj.binding_key() is None


@pytest.mark.live_only  # needs the project_dump API, not faked yet
def test_export_wrong_key(get_test_project: Generator[Project]) -> None:
    """test_export_wrong_key"""
    proj = get_test_project
    proj.key = tutil.NON_EXISTING_KEY
    with pytest.raises(exceptions.ObjectNotFound):
        proj.export_zip(asynchronous=True)
    with pytest.raises(exceptions.ObjectNotFound):
        proj.export_zip(asynchronous=False)


@pytest.mark.live_only  # needs the project_dump API, not faked yet
def test_import_wrong_key(get_test_project: Generator[Project]) -> None:
    """test_import_wrong_key"""
    proj = get_test_project
    proj.key = tutil.NON_EXISTING_KEY
    if tutil.SQ.edition() in (c.EE, c.DCE):
        with pytest.raises(exceptions.ObjectNotFound):
            proj.import_zip(asynchronous=True)
        with pytest.raises(exceptions.ObjectNotFound):
            proj.import_zip(asynchronous=False)
    else:
        with pytest.raises(exceptions.UnsupportedOperation):
            proj.import_zip(asynchronous=True)
        with pytest.raises(exceptions.UnsupportedOperation):
            proj.import_zip(asynchronous=False)


def test_ci(get_test_project: Generator[Project]) -> None:
    """test_ci"""
    proj = get_test_project
    assert proj.ci() == "unknown"
    proj.key = tutil.NON_EXISTING_KEY
    assert proj.ci() == "unknown"


def test_set_links(get_test_project: Generator[Project]) -> None:
    """test_set_links"""
    proj = get_test_project
    proj.set_links([{"name": "google", "url": "https://google.com"}])
    proj.key = tutil.NON_EXISTING_KEY
    with pytest.raises(exceptions.ObjectNotFound):
        proj.set_links([{"name": "yahoo", "url": "https://yahoo.com"}])


def test_set_tags(get_test_project: Generator[Project]) -> None:
    """test_set_tags"""
    proj = get_test_project

    assert proj.set_tags(tutil.TAGS)
    assert proj.get_tags() == sorted(tutil.TAGS)
    assert proj.set_tags(["foo"])
    assert proj.get_tags() == ["foo"]
    assert proj.set_tags([])
    assert len(proj.get_tags()) == 0
    assert not proj.set_tags(None)


def test_set_quality_gate(get_test_project: Generator[Project], get_test_quality_gate: Generator[qualitygates.QualityGate]) -> None:
    """test_set_quality_gate"""
    proj = get_test_project
    qg = get_test_quality_gate
    assert proj.set_quality_gate(qg.name)
    assert not proj.set_quality_gate(None)
    with pytest.raises(exceptions.ObjectNotFound):
        proj.set_quality_gate(tutil.NON_EXISTING_KEY)

    proj.key = tutil.NON_EXISTING_KEY
    with pytest.raises(exceptions.ObjectNotFound):
        proj.set_quality_gate(qg.name)


def test_ai_code_assurance(get_test_project: Generator[Project]) -> None:
    """test_ai_code_assurance"""
    proj = get_test_project
    if tutil.SQ.version() < (10, 7, 0) or tutil.SQ.edition() == c.CE:
        with pytest.raises(exceptions.UnsupportedOperation):
            proj.get_ai_code_assurance()
        return
    proj = get_test_project
    assert proj.set_contains_ai_code(True)
    assert proj.get_ai_code_assurance() in (
        "CONTAINS_AI_CODE",
        "AI_CODE_ASSURED",
        "AI_CODE_ASSURANCE_ON",
        "AI_CODE_ASSURANCE_OFF",
        "AI_CODE_ASSURANCE_PASS",
        "AI_CODE_ASSURANCE_FAIL",
        "NONE",
    )
    assert proj.set_contains_ai_code(False)
    assert proj.get_ai_code_assurance() == "NONE"
    proj.key = tutil.NON_EXISTING_KEY
    with pytest.raises(exceptions.ObjectNotFound):
        proj.set_contains_ai_code(True)
    with pytest.raises(exceptions.ObjectNotFound):
        proj.get_ai_code_assurance()
    with pytest.raises(exceptions.ObjectNotFound):
        proj.set_contains_ai_code(False)
    with pytest.raises(exceptions.ObjectNotFound):
        proj.get_ai_code_assurance()


def test_set_quality_profile(get_test_project: Generator[Project], get_test_qp: Generator[qualityprofiles.QualityProfile]) -> None:
    """test_set_quality_profile"""
    proj = get_test_project
    new_qp = get_test_qp
    assert proj.set_quality_profile(language=new_qp.language, quality_profile=new_qp.name)
    assert not proj.set_quality_profile(language="py", quality_profile=tutil.NON_EXISTING_KEY)
    assert not proj.set_quality_profile(language=tutil.NON_EXISTING_KEY, quality_profile=new_qp.name)
    proj.key = tutil.NON_EXISTING_KEY
    with pytest.raises(exceptions.ObjectNotFound):
        proj.set_quality_profile(language="py", quality_profile=new_qp.name)


@pytest.mark.live_only  # needs pull requests data, not faked yet
def test_branch_and_pr() -> None:
    """test_branch_and_pr"""
    if tutil.SQ.edition() == c.CE:
        pytest.skip("Branches and PR unsupported in SonarQube Community Build")
    proj = Project.get_object(tutil.SQ, tutil.LIVE_PROJECT)
    assert len(proj.get_branches_and_prs(filters={"branch": "*"})) >= 2
    assert len(proj.get_branches_and_prs(filters={"branch": "foobar"})) == 0
    assert len(proj.get_branches_and_prs(filters={"pullRequest": "*"})) == 2
    assert len(proj.get_branches_and_prs(filters={"pullRequest": "5"})) == 1


def test_audit_languages(get_test_project: Generator[Project]) -> None:
    """test_audit_languages"""
    proj = Project.get_object(tutil.SQ, tutil.LIVE_PROJECT)
    assert proj.audit_languages({"audit.projects.utilityLocs": False}) == []
    proj = get_test_project
    assert proj.audit_languages({"audit.projects.utilityLocs": True}) == []


@pytest.mark.live_only  # needs the project permissions API (#2515), not faked yet
def test_set_permissions(get_test_project: Generator[Project]) -> None:
    """test_set_permissions"""
    proj = get_test_project
    perms = proj.permissions().to_json()
    assert "tech-leads" in perms["groups"]
    proj.set_permissions([{"user": "admin", "permissions": ["admin", "user"]}, {"user": "olivier", "permissions": ["user"]}])
    # TODO @okorach: If project default visibility is Public the permission count is different
    perms = proj.permissions().to_json()
    assert "groups" not in perms
    assert len(perms["users"]) == 2


def test_project_key(get_test_project: Generator[Project]) -> None:
    """test_project_key"""
    assert get_test_project.project_key().startswith(f"{tutil.TEMP_KEY}-project")


def test_import_zips() -> None:
    """test_import_zips"""
    proj_list = [{"key": k, "name": k} for k in [tutil.PROJECT_0, tutil.PROJECT_1, tutil.PROJECT_2, "non-existing"]]
    if tutil.SQ.edition() == c.CE:
        with pytest.raises(exceptions.UnsupportedOperation):
            projects.import_zips(tutil.SQ, project_list=proj_list)
        return
    res = projects.import_zips(tutil.SQ, project_list=proj_list)
    assert len(res) == len(proj_list)
    assert sum(1 for r in res.values() if r["importStatus"] != "SUCCESS") == len(proj_list)
    Project.get_object(tutil.SQ, "non-existing").delete()


@pytest.mark.live_only  # needs the project_dump API, not faked yet
def test_export_zips() -> None:
    """test_import_zips"""
    PROJ_WITH_NO_LOC = "project-without-analyses"
    proj_list = [tutil.PROJECT_0, tutil.PROJECT_1, tutil.PROJECT_2, tutil.NON_EXISTING_KEY, PROJ_WITH_NO_LOC]
    regexp = f"({'|'.join(proj_list)})"
    res = {r["key"]: r for r in projects.export_zips(tutil.SQ, key_regexp=regexp, skip_zero_loc=True)}
    for proj in proj_list[:3]:
        assert res[proj]["exportStatus"] == "SUCCESS"
    assert tutil.NON_EXISTING_KEY not in res
    assert res[PROJ_WITH_NO_LOC]["exportStatus"] == "SKIPPED/ZERO_LOC"
    res = {r["key"]: r for r in projects.export_zips(tutil.SQ, key_regexp=regexp, skip_zero_loc=False)}
    assert res[PROJ_WITH_NO_LOC]["exportStatus"] == "SUCCESS/ZERO_LOC"


def test_sorted_search() -> None:
    """test_sorted_search"""
    proj_list = projects.Project.search(tutil.SQ)
    assert sorted(proj_list.keys()) == list(proj_list.keys())

    proj_list = projects.Project.search(tutil.SQ, use_cache=True)
    assert sorted(proj_list.keys()) == list(proj_list.keys())


def test_last_analysis() -> None:
    """test_last_analysis"""
    proj = Project.get_object(tutil.SQ, key=tutil.LIVE_PROJECT)
    last_analysis = proj.last_analysis()
    assert last_analysis is not None
    assert isinstance(last_analysis, type(proj.last_analysis()))


def test_last_analysis_with_branches() -> None:
    """test_last_analysis_with_branches"""
    if tutil.SQ.edition() == c.CE:
        pytest.skip("Branches unsupported in SonarQube Community Edition")
    proj = Project.get_object(tutil.SQ, key=tutil.LIVE_PROJECT)
    last_analysis_without_branches = proj.last_analysis(include_branches=False)
    last_analysis_with_branches = proj.last_analysis(include_branches=True)
    assert last_analysis_with_branches is not None
    # The result with branches should be >= the result without branches
    if last_analysis_without_branches:
        assert last_analysis_with_branches >= last_analysis_without_branches


def test_last_analysis_any_takes_pull_requests_into_account() -> None:
    """A recent PR analysis makes the project recent even if main branch and branches are old (#2470)"""
    from datetime import datetime, timezone
    from unittest.mock import MagicMock

    old = datetime(2020, 1, 1, tzinfo=timezone.utc)
    recent = datetime(2026, 10, 20, tzinfo=timezone.utc)
    pr = MagicMock()
    pr.last_analysis.return_value = recent
    proj = MagicMock()
    proj.last_analysis.return_value = old
    proj.pull_requests.return_value = {"1": pr}
    assert Project.last_analysis_any(proj) == recent

    # No PR: falls back to project/branches date
    proj.pull_requests.return_value = {}
    assert Project.last_analysis_any(proj) == old

    # PRs not supported (Community Edition)
    proj.pull_requests.side_effect = exceptions.UnsupportedOperation("no PR")
    assert Project.last_analysis_any(proj) == old

    # Never analyzed
    proj.last_analysis.return_value = None
    assert Project.last_analysis_any(proj) is None
