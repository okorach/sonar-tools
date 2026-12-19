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
"""Fake projects, branches, pull requests, background tasks, analyses, measures and metrics APIs, and their initial data"""

from __future__ import annotations

import uuid
from typing import Any

from .aggregations import app_component_json, portfolio_component_json, projects_of
from .routes import paginate, require
from .server import ApiError, FakeSonarQube, Request, route, seeder

LIVE_PROJECT = "okorach-oss_sonar-tools"
NAMED_PROJECTS = (
    LIVE_PROJECT,
    "test:project1",
    "test:project2",
    "test:project3",
    "test:project4",
    "test:proyecto5",
    "TEST",
    "demo:java-security",
    "test:carbon",
    "12k-issues-flat-100-files",
    "12k-issues-flat-120-files",
    "12k-issues-2-dirs",
    "TESTSYNC",
    "test:juice-shop",
)
BRANCHES = ("develop", "release-3.x", "feature/new-feature", "release-2.x")
NBR_BULK_PROJECTS = 80
_DATE = "2026-12-01T10:00:00+0000"

#: key, type, domain, name
_METRICS = (
    ("ncloc", "INT", "Size", "Lines of Code"),
    ("lines", "INT", "Size", "Lines"),
    ("files", "INT", "Size", "Files"),
    ("functions", "INT", "Size", "Functions"),
    ("classes", "INT", "Size", "Classes"),
    ("statements", "INT", "Size", "Statements"),
    ("comment_lines", "INT", "Size", "Comment Lines"),
    ("comment_lines_density", "PERCENT", "Size", "Comments (%)"),
    ("ncloc_language_distribution", "DATA", "Size", "Lines of Code Per Language"),
    ("coverage", "PERCENT", "Coverage", "Coverage"),
    ("new_coverage", "PERCENT", "Coverage", "Coverage on New Code"),
    ("line_coverage", "PERCENT", "Coverage", "Line Coverage"),
    ("branch_coverage", "PERCENT", "Coverage", "Condition Coverage"),
    ("duplicated_lines_density", "PERCENT", "Duplications", "Duplicated Lines (%)"),
    ("new_duplicated_lines_density", "PERCENT", "Duplications", "Duplicated Lines (%) on New Code"),
    ("bugs", "INT", "Reliability", "Bugs"),
    ("vulnerabilities", "INT", "Security", "Vulnerabilities"),
    ("code_smells", "INT", "Maintainability", "Code Smells"),
    ("security_hotspots", "INT", "Security", "Security Hotspots"),
    ("violations", "INT", "Issues", "Issues"),
    ("new_violations", "INT", "Issues", "New Issues"),
    ("reliability_rating", "RATING", "Reliability", "Reliability Rating"),
    ("security_rating", "RATING", "Security", "Security Rating"),
    ("sqale_rating", "RATING", "Maintainability", "Maintainability Rating"),
    ("sqale_index", "WORK_DUR", "Maintainability", "Technical Debt"),
    ("alert_status", "LEVEL", "Releasability", "Quality Gate Status"),
    ("quality_gate_details", "DATA", "Releasability", "Quality Gate Details"),
    ("software_quality_maintainability_issues", "INT", "Maintainability", "Maintainability Issues"),
    ("software_quality_reliability_issues", "INT", "Reliability", "Reliability Issues"),
    ("software_quality_security_issues", "INT", "Security", "Security Issues"),
)


def _new_branch(name: str, main: bool = False, with_analysis: bool = True) -> dict[str, Any]:
    return {
        "name": name,
        "isMain": main,
        "type": "BRANCH",
        "status": {"qualityGateStatus": "OK"},
        "commit": {"sha": uuid.uuid4().hex},
        "excludedFromPurge": main,
        **({"analysisDate": _DATE} if with_analysis else {}),
    }


def _measures(seed: int) -> dict[str, str]:
    ncloc = 1000 * (seed % 50 + 1)
    return {
        "ncloc": str(ncloc),
        "lines": str(int(ncloc * 1.4)),
        "files": str(ncloc // 100),
        "functions": str(ncloc // 20),
        "classes": str(ncloc // 200),
        "statements": str(ncloc // 2),
        "comment_lines": str(ncloc // 5),
        "comment_lines_density": "12.5",
        "ncloc_language_distribution": f"py={ncloc * 3 // 4};java={ncloc // 4}",
        "coverage": "75.0",
        "line_coverage": "76.0",
        "duplicated_lines_density": "2.1",
        "bugs": "1",
        "vulnerabilities": "0",
        "code_smells": "12",
        "security_hotspots": "2",
        "violations": "13",
        "reliability_rating": "1.0",
        "security_rating": "1.0",
        "sqale_rating": "1.0",
        "sqale_index": "120",
        "alert_status": "OK",
    }


def new_project(fake: FakeSonarQube, key: str, name: str | None = None, visibility: str = "public", analyzed: bool = False) -> dict[str, Any]:
    """Creates a project in the fake store"""
    proj = {
        "key": key,
        "name": name or key,
        "qualifier": "TRK",
        "visibility": visibility,
        "tags": [],
        "branches": {"main": _new_branch("main", main=True, with_analysis=analyzed)},
        "pull_requests": {},
        "measures": _measures(sum(map(ord, key))) if analyzed else {},
        "links": {},
        "analyses": [],
        "tasks": [],
        "quality_gate": None,
        "profiles": {},
        "ai_code": False,
    }
    fake.store.projects[key] = proj
    if analyzed:
        _add_task(fake, proj)
    return proj


def _add_task(fake: FakeSonarQube, proj: dict[str, Any], branch: str = "main") -> dict[str, Any]:
    task = {
        "id": str(uuid.uuid4()) if fake.version >= (10, 0, 0) else uuid.uuid4().hex[:20].upper().replace("0", "A"),
        "type": "REPORT",
        "componentId": proj["key"],
        "componentKey": proj["key"],
        "componentName": proj["name"],
        "componentQualifier": "TRK",
        "analysisId": uuid.uuid4().hex,
        "status": "SUCCESS",
        "branch": branch,
        "branchType": "BRANCH",
        "submittedAt": _DATE,
        "submitterLogin": "admin",
        "startedAt": _DATE,
        "executedAt": _DATE,
        "executionTimeMs": 5000,
        "hasScannerContext": True,
        "warningCount": 1,
        "warnings": ["Fake analysis warning"],
        "scannerContext": "sonar.exclusions=**/*.json\nsonar.sources=src",
        "isLast": True,
    }
    proj["tasks"].insert(0, task)
    proj["analyses"].insert(0, {"key": uuid.uuid4().hex, "date": _DATE, "events": [], "projectVersion": "1.0", "branch": branch})
    return task


@seeder
def seed_projects(fake: FakeSonarQube) -> None:
    """The projects the tests expect to find, with branches, measures and tasks"""
    for i, key in enumerate(NAMED_PROJECTS):
        proj = new_project(fake, key, analyzed=True)
        if fake.edition != "community":
            for name in BRANCHES if key in (LIVE_PROJECT, "test:project1") else BRANCHES[:1]:
                proj["branches"][name] = _new_branch(name)
        proj["measures"] |= {"ncloc": str(12000 + i * 1000)}
        proj["tags"] = ["tests", "fake"]
        if key == LIVE_PROJECT and fake.edition != "community":
            for pr in ("5", "7"):
                proj["pull_requests"][pr] = {
                    "key": pr,
                    "title": f"Fake pull request {pr}",
                    "branch": f"feature-{pr}",
                    "base": "master",
                    "status": {"qualityGateStatus": "OK"},
                    "analysisDate": _DATE,
                    "target": "master",
                }
            proj["branches"]["master"] = proj["branches"].pop("main") | {"name": "master"}
    for i in range(NBR_BULK_PROJECTS):
        new_project(fake, f"bulk-project-{i:03d}", analyzed=True)


# ----- Projects -----


def _proj(fake: FakeSonarQube, key: str) -> dict[str, Any]:
    if key not in fake.store.projects:
        raise ApiError(404, f"Project '{key}' not found")
    return fake.store.projects[key]


def _component(fake: FakeSonarQube, req: Request, param: str = "component") -> tuple[dict[str, Any], dict[str, Any]]:
    """Returns the project and branch designated by the component (or project) and branch request parameters"""
    key = req.params.get(param) or req.params.get("project") or req.params.get("key") or ""
    if key not in fake.store.projects:
        raise ApiError(404, f"Component key '{key}' not found")
    proj = fake.store.projects[key]
    branch_name = req.params.get("branch")
    if "pullRequest" in req.params:
        pr = proj["pull_requests"].get(req.params["pullRequest"])
        if pr is None:
            raise ApiError(404, f"Pull request '{req.params['pullRequest']}' in project '{key}' not found")
        return proj, pr
    if branch_name is None:
        return proj, next(b for b in proj["branches"].values() if b["isMain"])
    if branch_name not in proj["branches"]:
        raise ApiError(404, f"Component '{key}' on branch '{branch_name}' not found")
    return proj, proj["branches"][branch_name]


def _proj_json(proj: dict[str, Any]) -> dict[str, Any]:
    main = next(b for b in proj["branches"].values() if b["isMain"])
    data = {k: proj[k] for k in ("key", "name", "qualifier", "visibility", "tags")}
    return data | ({"lastAnalysisDate": main["analysisDate"], "analysisDate": main["analysisDate"]} if "analysisDate" in main else {})


@route("POST", "/api/projects/create")
def projects_create(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Creates a project"""
    key = require(req, "project")
    if key in fake.store.projects:
        raise ApiError(400, f'Could not create Project with key: "{key}". A similar key already exists: "{key}"')
    proj = new_project(fake, key, req.params.get("name", key), req.params.get("visibility", "public"))
    return {"project": _proj_json(proj)}


@route("GET", "/api/projects/search")
def projects_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Searches projects (administration API)"""
    keys = [k for k in req.params.get("projects", "").split(",") if k]
    q = req.params.get("q", "").lower()
    items = [_proj_json(p) for k, p in sorted(fake.store.projects.items()) if (not keys or k in keys) and q in k.lower()]
    return paginate(req, "components", items)


@route("GET", "/api/components/search_projects")
def components_search_projects(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Searches projects (as in the Projects page)"""
    q = req.params.get("q", "").lower()
    if "qualifier = APP" in req.params.get("filter", ""):
        apps = [app_component_json(a) for k, a in sorted(fake.store.applications.items()) if q in k.lower() or q in a["name"].lower()]
        return paginate(req, "components", apps)
    items = [_proj_json(p) | {"organization": None} for k, p in sorted(fake.store.projects.items()) if q in k.lower() or q in p["name"].lower()]
    return paginate(req, "components", items)


@route("POST", "/api/projects/delete")
def projects_delete(fake: FakeSonarQube, req: Request) -> None:
    """Deletes a project"""
    del fake.store.projects[_proj(fake, require(req, "project"))["key"]]


@route("POST", "/api/projects/update_key")
def projects_update_key(fake: FakeSonarQube, req: Request) -> None:
    """Changes the key of a project"""
    proj = _proj(fake, require(req, "from"))
    new_key = require(req, "to")
    if new_key in fake.store.projects:
        raise ApiError(400, f"Could not update key: key '{new_key}' already exists")
    del fake.store.projects[proj["key"]]
    proj["key"] = new_key
    fake.store.projects[new_key] = proj


@route("POST", "/api/projects/update_visibility")
def projects_update_visibility(fake: FakeSonarQube, req: Request) -> None:
    """Changes the visibility of a project, application or portfolio"""
    key = require(req, "project")
    target = fake.store.applications.get(key) or fake.store.portfolios.get(key) or _proj(fake, key)
    target["visibility"] = require(req, "visibility")


@route("POST", "/api/projects/set_contains_ai_code")
def projects_set_ai_code(fake: FakeSonarQube, req: Request) -> None:
    """Flags a project as containing AI code"""
    _proj(fake, require(req, "project"))["ai_code"] = req.params.get("contains_ai_code", "false") == "true"


@route("POST", "/api/project_tags/set")
def project_tags_set(fake: FakeSonarQube, req: Request) -> None:
    """Sets the tags of a project"""
    _proj(fake, require(req, "project"))["tags"] = [t for t in require(req, "tags").split(",") if t]


@route("GET", "/api/components/show")
def components_show(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Shows a project, application or portfolio"""
    if (key := req.params.get("component", "")) in fake.store.applications:
        return {"component": app_component_json(fake.store.applications[key]), "ancestors": []}
    if key in fake.store.portfolios:
        return {"component": portfolio_component_json(fake.store.portfolios[key], fake), "ancestors": []}
    proj, branch = _component(fake, req)
    return {"component": _proj_json(proj) | ({"analysisDate": branch["analysisDate"]} if "analysisDate" in branch else {}), "ancestors": []}


@route("GET", "/api/navigation/component")
def navigation_component(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Navigation data of a project, application or portfolio, used by sonar-tools to refresh an object"""
    if (key := req.params.get("component", "")) in fake.store.applications:
        return app_component_json(fake.store.applications[key]) | {"extensions": []}
    if key in fake.store.portfolios:
        return portfolio_component_json(fake.store.portfolios[key], fake) | {"extensions": []}
    proj, branch = _component(fake, req)
    data = {"key": proj["key"], "name": proj["name"], "qualifier": "TRK", "visibility": proj["visibility"], "qualityProfiles": [], "extensions": []}
    return data | ({"analysisDate": branch["analysisDate"], "version": "1.0"} if "analysisDate" in branch else {})


@route("GET", "/api/project_links/search")
def project_links_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Links of a project"""
    return {"links": list(_proj(fake, req.params.get("projectKey", req.params.get("projectId", "")))["links"].values())}


@route("POST", "/api/project_links/create")
def project_links_create(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Adds a link to a project"""
    link = {"id": uuid.uuid4().hex, "name": require(req, "name"), "type": "external", "url": require(req, "url")}
    _proj(fake, req.params.get("projectKey", req.params.get("projectId", "")))["links"][link["id"]] = link
    return {"link": link}


@route("POST", "/api/qualitygates/select")
def qg_select(fake: FakeSonarQube, req: Request) -> None:
    """Associates a quality gate to a project"""
    gate = require(req, "gateName")
    if gate not in fake.store.quality_gates:
        raise ApiError(404, f"No quality gate has been found for name {gate}")
    _proj(fake, req.params.get("projectKey", req.params.get("project", "")))["quality_gate"] = gate


@route("POST", "/api/qualityprofiles/add_project")
def qp_add_project(fake: FakeSonarQube, req: Request) -> None:
    """Associates a quality profile to a project"""
    proj = _proj(fake, require(req, "project"))
    qp = fake.store.quality_profiles.get(req.params.get("key", ""))
    if qp is None:
        qp = next(
            (
                p
                for p in fake.store.quality_profiles.values()
                if p["name"] == req.params.get("qualityProfile") and p["language"] == req.params.get("language")
            ),
            None,
        )
    if qp is None:
        raise ApiError(404, "Quality Profile does not exist")
    proj["profiles"][qp["language"]] = qp["key"]
    qp["projects"].add(proj["key"])


# ----- Branches and pull requests -----


def _branch_json(branch: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in branch.items()}


@route("GET", "/api/project_branches/list")
def branches_list(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Lists the branches of a project (only the main branch on Community Build)"""
    proj = _proj(fake, require(req, "project"))
    branches = [b for b in proj["branches"].values() if b["isMain"] or fake.edition != "community"]
    return {"branches": [_branch_json(b) for b in branches]}


@route("POST", "/api/project_branches/rename")
def branches_rename(fake: FakeSonarQube, req: Request) -> None:
    """Renames the main branch"""
    proj = _proj(fake, require(req, "project"))
    main = next(b for b in proj["branches"].values() if b["isMain"])
    del proj["branches"][main["name"]]
    main["name"] = require(req, "name")
    proj["branches"][main["name"]] = main


@route("POST", "/api/project_branches/delete")
def branches_delete(fake: FakeSonarQube, req: Request) -> None:
    """Deletes a branch"""
    proj = _proj(fake, require(req, "project"))
    name = require(req, "branch")
    if name not in proj["branches"] or proj["branches"][name]["isMain"]:
        raise ApiError(400, f"Branch '{name}' not found or is the main branch")
    del proj["branches"][name]


@route("POST", "/api/project_branches/set_automatic_deletion_protection")
def branches_protect(fake: FakeSonarQube, req: Request) -> None:
    """Protects a branch from automatic deletion"""
    proj = _proj(fake, require(req, "project"))
    name = require(req, "branch")
    if name not in proj["branches"]:
        raise ApiError(404, f"Branch '{name}' not found")
    proj["branches"][name]["excludedFromPurge"] = req.params.get("value", "false") == "true"


@route("GET", "/api/project_pull_requests/list")
def pull_requests_list(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Lists the pull requests of a project"""
    return {"pullRequests": list(_proj(fake, require(req, "project"))["pull_requests"].values())}


# ----- Background tasks and analyses -----


@route("GET", "/api/ce/activity")
def ce_activity(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Background tasks activity"""
    keys = [req.params["component"]] if "component" in req.params else list(fake.store.projects)
    tasks = [t for k in keys if k in fake.store.projects for t in fake.store.projects[k]["tasks"]]
    if "status" in req.params:
        tasks = [t for t in tasks if t["status"] in req.params["status"].split(",")]
    if "type" in req.params:
        tasks = [t for t in tasks if t["type"] == req.params["type"]]
    return paginate(req, "tasks", tasks)


@route("GET", "/api/ce/task")
def ce_task(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """A background task, with its scanner context and warnings if requested"""
    task_id = require(req, "id")
    for proj in fake.store.projects.values():
        for task in proj["tasks"]:
            if task["id"] == task_id:
                return {"task": task}
    raise ApiError(404, f"Task '{task_id}' not found")


@route("GET", "/api/project_analyses/search")
def project_analyses_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Analyses of a project"""
    proj = _proj(fake, require(req, "project"))
    return paginate(req, "analyses", [a for a in proj["analyses"] if req.params.get("branch") in (None, a["branch"])])


# ----- Measures and metrics -----


@route("GET", "/api/metrics/search")
def metrics_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Lists the metrics"""
    metrics = [
        {
            "id": str(i),
            "key": k,
            "type": t,
            "name": n,
            "description": n,
            "domain": d,
            "direction": 0,
            "qualitative": False,
            "hidden": False,
            "custom": False,
        }
        for i, (k, t, d, n) in enumerate(_METRICS)
    ]
    out = paginate(req, "metrics", metrics)
    out["total"] = len(metrics)
    return out


@route("GET", "/api/measures/component")
def measures_component(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Measures of a project, branch, application or portfolio"""
    if (key := req.params.get("component", "")) in fake.store.applications or key in fake.store.portfolios:
        wanted = [k for k in req.params.get("metricKeys", "").split(",") if k]
        known = {m for p in projects_of(fake, key) or () for m in fake.store.projects[p]["measures"]}
        wanted = [k for k in wanted if k in known]
        sums = {k: f"{sum(float(fake.store.projects[p]['measures'].get(k, 0) or 0) for p in projects_of(fake, key) or ()):.0f}" for k in wanted}
        qualifier = "APP" if key in fake.store.applications else "VW"
        name = (fake.store.applications.get(key) or fake.store.portfolios[key])["name"]
        return {"component": {"key": key, "name": name, "qualifier": qualifier, "measures": [{"metric": k, "value": v} for k, v in sums.items()]}}
    proj, _ = _component(fake, req)
    wanted = [k for k in req.params.get("metricKeys", "").split(",") if k]
    measures = [{"metric": k, "value": v} for k, v in proj["measures"].items() if not wanted or k in wanted]
    return {"component": {"key": proj["key"], "name": proj["name"], "qualifier": "TRK", "measures": measures}}


# ----- New code period, AI code assurance, permissions, portfolios/applications -----


def _nc_store(fake: FakeSonarQube, project: str | None) -> dict[str, Any]:
    return fake.store.project_settings.setdefault(f"__nc__{project or ''}", {})


@route("GET", "/api/new_code_periods/show")
def new_code_periods_show(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """New code period of the platform, a project or a branch (the default PREVIOUS_VERSION, inherited below global level)"""
    project, branch = req.params.get("project"), req.params.get("branch")
    if project is None:
        return _nc_store(fake, None).get("*", {"type": "PREVIOUS_VERSION"})
    _proj(fake, project)
    own = _nc_store(fake, project)
    data = own.get(branch or "*") or ({} if branch else None) or _nc_store(fake, None).get("*", {"type": "PREVIOUS_VERSION"})
    inherited = not (own.get(branch or "*"))
    if not data:
        data = own.get("*") or _nc_store(fake, None).get("*", {"type": "PREVIOUS_VERSION"})
    if "value" in data:
        data = data | {"effectiveValue": data["value"]}
    return data | {"inherited": inherited, "projectKey": project, "branchKey": branch or "main"}


@route("GET", "/api/new_code_periods/list")
def new_code_periods_list(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """New code periods of all the branches of a project"""
    proj = _proj(fake, require(req, "project"))
    return {"newCodePeriods": [{"projectKey": proj["key"], "branchKey": b, "type": "PREVIOUS_VERSION", "inherited": True} for b in proj["branches"]]}


@route("POST", "/api/new_code_periods/set")
def new_code_periods_set(fake: FakeSonarQube, req: Request) -> None:
    """Sets the new code period of the platform, a project or a branch"""
    nc_type = require(req, "type")
    project = req.params.get("project")
    if project is not None:
        _proj(fake, project)
    data = {"type": nc_type} | ({"value": req.params["value"]} if "value" in req.params else {})
    _nc_store(fake, project)[req.params.get("branch") or "*"] = data


@route("POST", "/api/new_code_periods/unset")
def new_code_periods_unset(fake: FakeSonarQube, req: Request) -> None:
    """Unsets the new code period of a project or branch"""
    _nc_store(fake, req.params.get("project")).pop(req.params.get("branch") or "*", None)


@route("POST", "/api/project_branches/set_main", since=(10, 0, 0))
def branches_set_main(fake: FakeSonarQube, req: Request) -> None:
    """Makes a branch the main branch"""
    proj = _proj(fake, require(req, "project"))
    name = require(req, "branch")
    if name not in proj["branches"]:
        raise ApiError(404, f"Branch '{name}' not found")
    for b in proj["branches"].values():
        b["isMain"] = b["name"] == name


@route("GET", "/api/project_branches/get_ai_code_assurance")
def branches_ai_code_assurance(fake: FakeSonarQube, req: Request) -> dict[str, str]:
    """AI code assurance level of a branch"""
    _component(fake, req, "project")
    return {"aiCodeAssurance": "NONE"}
