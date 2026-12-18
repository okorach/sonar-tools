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
"""Fake applications and portfolios APIs (Enterprise Edition and above)"""

from __future__ import annotations

import re
from typing import Any

from .routes import paginate, require
from .server import ApiError, FakeSonarQube, Request, route, seeder

_EE = ("enterprise", "datacenter")


def _main_branch(fake: FakeSonarQube, project: str) -> str:
    if project not in fake.store.projects:
        raise ApiError(404, f"Project '{project}' not found")
    return next(b["name"] for b in fake.store.projects[project]["branches"].values() if b["isMain"])


def _check_branch(fake: FakeSonarQube, project: str, branch: str) -> None:
    _main_branch(fake, project)
    if branch not in fake.store.projects[project]["branches"]:
        raise ApiError(404, f"Branch '{branch}' not found in project '{project}'")


def projects_of(fake: FakeSonarQube, key: str, branch: str | None = None) -> set[str] | None:
    """The projects making a component: the project itself, or the projects of an application branch or portfolio. None if no such component"""
    if key in fake.store.projects:
        return {key}
    if key in fake.store.applications:
        app = fake.store.applications[key]
        if branch is not None and branch not in app["branches"]:
            raise ApiError(404, f"Component '{key}' on branch '{branch}' not found")
        br = app["branches"][branch] if branch else next(b for b in app["branches"].values() if b["isMain"])
        return set(br["projects"])
    if key in fake.store.portfolios:
        return set(_selected_projects(fake, fake.store.portfolios[key]))
    return None


# ----- Applications -----


def _app(fake: FakeSonarQube, key: str) -> dict[str, Any]:
    if key not in fake.store.applications:
        raise ApiError(404, f"Application '{key}' not found")
    return fake.store.applications[key]


def _app_projects(fake: FakeSonarQube, branch: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {"key": p, "name": fake.store.projects[p]["name"], "branch": b, "enabled": True, "selected": True}
        for p, b in sorted(branch["projects"].items())
        if p in fake.store.projects
    ]


def app_component_json(app: dict[str, Any]) -> dict[str, Any]:
    """The app as returned by components/show, components/search_projects and navigation/component"""
    return {
        "key": app["key"],
        "name": app["name"],
        "qualifier": "APP",
        "visibility": app["visibility"],
        "description": app["description"],
        "tags": app["tags"],
        "isFavorite": False,
    }


@route("POST", "/api/applications/create", editions=_EE)
def apps_create(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Creates an application"""
    key, name = req.params.get("key") or require(req, "name"), require(req, "name")
    if key in fake.store.applications:
        raise ApiError(400, f"Could not create Application, key already exists: {key}")
    app = {
        "key": key,
        "name": name,
        "description": req.params.get("description", ""),
        "visibility": req.params.get("visibility", "private"),
        "tags": [],
        "branches": {"main": {"name": "main", "isMain": True, "projects": {}}},
    }
    fake.store.applications[key] = app
    return {"application": app_component_json(app)}


@route("GET", "/api/applications/show", editions=_EE)
def apps_show(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Shows an application, or one of its branches"""
    app = _app(fake, require(req, "application"))
    data = {"key": app["key"], "name": app["name"], "description": app["description"], "visibility": app["visibility"]}
    if (branch_name := req.params.get("branch")) is not None:
        if branch_name not in app["branches"]:
            raise ApiError(404, f"Application '{app['key']}' has no branch '{branch_name}'")
        br = app["branches"][branch_name]
        return {"application": data | {"branch": branch_name, "isMain": br["isMain"], "projects": _app_projects(fake, br)}}
    main = next(b for b in app["branches"].values() if b["isMain"])
    branches = [{"name": b["name"], "isMain": b["isMain"]} for b in app["branches"].values()]
    return {"application": data | {"branches": branches, "projects": _app_projects(fake, main)}}


@route("POST", "/api/applications/update", editions=_EE)
def apps_update(fake: FakeSonarQube, req: Request) -> None:
    """Updates the name and description of an application"""
    app = _app(fake, require(req, "application"))
    for field_name in ("name", "description"):
        if field_name in req.params:
            app[field_name] = req.params[field_name]


@route("POST", "/api/applications/delete", editions=_EE)
def apps_delete(fake: FakeSonarQube, req: Request) -> None:
    """Deletes an application"""
    key = _app(fake, require(req, "application"))["key"]
    del fake.store.applications[key]
    fake.store.perms.pop(key, None)
    for p in fake.store.portfolios.values():
        p["apps"].pop(key, None)


@route("POST", "/api/applications/add_project", editions=_EE)
def apps_add_project(fake: FakeSonarQube, req: Request) -> None:
    """Adds the main branch of a project to the main branch of an application"""
    app, project = _app(fake, require(req, "application")), require(req, "project")
    main = next(b for b in app["branches"].values() if b["isMain"])
    if project in main["projects"]:
        raise ApiError(400, f"Project '{project}' is already part of application '{app['key']}'")
    main["projects"][project] = _main_branch(fake, project)


@route("POST", "/api/applications/remove_project", editions=_EE)
def apps_remove_project(fake: FakeSonarQube, req: Request) -> None:
    """Removes a project from all the branches of an application"""
    app, project = _app(fake, require(req, "application")), require(req, "project")
    if not any(project in b["projects"] for b in app["branches"].values()):
        raise ApiError(404, f"Project '{project}' is not part of application '{app['key']}'")
    for b in app["branches"].values():
        b["projects"].pop(project, None)


@route("POST", "/api/applications/set_tags", editions=_EE)
def apps_set_tags(fake: FakeSonarQube, req: Request) -> None:
    """Sets the tags of an application"""
    _app(fake, require(req, "application"))["tags"] = [t for t in require(req, "tags").split(",") if t]


@route("POST", "/api/applications/refresh", editions=_EE)
def apps_refresh(fake: FakeSonarQube, req: Request) -> None:
    """Recomputes an application (nothing to do)"""
    if key := req.params.get("application") or req.params.get("key"):
        _app(fake, key)


def _branch_projects(fake: FakeSonarQube, req: Request) -> dict[str, str]:
    projects, branches = req.multi.get("project", []), req.multi.get("projectBranch", [])
    if len(projects) != len(branches):
        raise ApiError(400, "Each 'project' must have a 'projectBranch'")
    for proj, br in zip(projects, branches):
        _check_branch(fake, proj, br)
    return dict(zip(projects, branches))


@route("POST", "/api/applications/create_branch", editions=_EE)
def apps_create_branch(fake: FakeSonarQube, req: Request) -> None:
    """Creates an application branch"""
    app, name = _app(fake, require(req, "application")), require(req, "branch")
    if name in app["branches"]:
        raise ApiError(400, f"Branch '{name}' already exists in application '{app['key']}'")
    app["branches"][name] = {"name": name, "isMain": False, "projects": _branch_projects(fake, req)}


@route("POST", "/api/applications/update_branch", editions=_EE)
def apps_update_branch(fake: FakeSonarQube, req: Request) -> None:
    """Updates an application branch (name and project branches)"""
    app, name = _app(fake, require(req, "application")), require(req, "branch")
    if name not in app["branches"]:
        raise ApiError(404, f"Application '{app['key']}' has no branch '{name}'")
    br = app["branches"].pop(name)
    br["projects"] = _branch_projects(fake, req) if "project" in req.multi else br["projects"]
    new_name = req.params.get("name", name)
    br["name"] = new_name
    app["branches"][new_name] = br


@route("POST", "/api/applications/delete_branch", editions=_EE)
def apps_delete_branch(fake: FakeSonarQube, req: Request) -> None:
    """Deletes an application branch"""
    app, name = _app(fake, require(req, "application")), require(req, "branch")
    if name not in app["branches"]:
        raise ApiError(404, f"Application '{app['key']}' has no branch '{name}'")
    if app["branches"][name]["isMain"]:
        raise ApiError(400, "Main branch of an application can't be deleted")
    del app["branches"][name]


# ----- Portfolios -----


def _portfolio(fake: FakeSonarQube, key: str) -> dict[str, Any]:
    if key not in fake.store.portfolios:
        raise ApiError(404, f"Portfolio not found: {key}")
    return fake.store.portfolios[key]


def _new_portfolio(key: str, name: str, parent: str | None, **kwargs: str) -> dict[str, Any]:
    return {
        "key": key,
        "name": name,
        "description": kwargs.get("description", ""),
        "visibility": kwargs.get("visibility", "private"),
        "parent": parent,
        "mode": "NONE",
        "projects": {},
        "tags": [],
        "regexp": "",
        "branch": None,
        "apps": {},
        "refs": [],
    }


def portfolio_component_json(p: dict[str, Any], fake: FakeSonarQube | None = None) -> dict[str, Any]:
    """The portfolio as returned by views/search, components/show and navigation/component"""
    data: dict[str, Any] = {
        "key": p["key"],
        "name": p["name"],
        "qualifier": "SVW" if p["parent"] else "VW",
        "visibility": p["visibility"],
        "description": p["description"],
        "selectionMode": p["mode"],
    }
    if p["mode"] == "MANUAL" and fake is not None:
        data["selectedProjects"] = [
            {"projectKey": k, **({"selectedBranches": sorted(b)} if b else {})} for k, b in sorted(p["projects"].items()) if k in fake.store.projects
        ]
    elif p["mode"] == "TAGS":
        data |= {"tags": p["tags"], "branch": p["branch"]}
    elif p["mode"] == "REGEXP":
        data |= {"regexp": p["regexp"], "branch": p["branch"]}
    elif p["mode"] == "REST":
        data["branch"] = p["branch"]
    return data


def _view_json(fake: FakeSonarQube, p: dict[str, Any]) -> dict[str, Any]:
    data = portfolio_component_json(p, fake)
    subs = [_view_json(fake, s) for s in fake.store.portfolios.values() if s["parent"] == p["key"]]
    subs += [
        {"key": f"{p['key']}:{r}", "originalKey": r, "name": fake.store.portfolios[r]["name"], "qualifier": "VW"}
        for r in p["refs"]
        if r in fake.store.portfolios
    ]
    for app_key, branches in sorted(p["apps"].items()):
        app = fake.store.applications.get(app_key)
        if app is not None:
            sel = [b for b in app["branches"] if (app["branches"][b]["isMain"] and not branches) or b in branches]
            subs.append({"key": f"{p['key']}:{app_key}", "originalKey": app_key, "name": app["name"], "qualifier": "APP", "selectedBranches": sel})
    if subs:
        data["subViews"] = subs
    return data


def _selected_projects(fake: FakeSonarQube, p: dict[str, Any]) -> list[str]:
    if p["mode"] == "MANUAL":
        return sorted(k for k in p["projects"] if k in fake.store.projects)
    if p["mode"] == "TAGS":
        return sorted(k for k, pr in fake.store.projects.items() if set(pr["tags"]) & set(p["tags"]))
    if p["mode"] == "REGEXP":
        return sorted(k for k in fake.store.projects if re.fullmatch(p["regexp"], k))
    return []


@route("POST", "/api/views/create", editions=_EE)
def views_create(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Creates a portfolio or sub portfolio"""
    name = require(req, "name")
    key = req.params.get("key") or name
    if key in fake.store.portfolios:
        raise ApiError(400, f"Could not create Portfolio, key already exists: {key}")
    parent = req.params.get("parent")
    if parent is not None:
        _portfolio(fake, parent)
    p = _new_portfolio(key, name, parent, **{k: v for k, v in req.params.items() if k in ("description", "visibility")})
    fake.store.portfolios[key] = p
    return {"portfolio": portfolio_component_json(p)}


@route("GET", "/api/views/show", editions=_EE)
def views_show(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Shows a portfolio with its sub portfolios"""
    return _view_json(fake, _portfolio(fake, require(req, "key")))


@route("GET", "/api/views/search", editions=_EE)
def views_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Searches portfolios"""
    q = req.params.get("q", "").lower()
    items = [
        portfolio_component_json(p, fake)
        for k, p in sorted(fake.store.portfolios.items())
        if (q in k.lower() or q in p["name"].lower()) and (p["parent"] is None or q != "" or "SVW" in req.params.get("qualifiers", ""))
    ]
    return paginate(req, "components", items)


@route("POST", "/api/views/update", editions=_EE)
def views_update(fake: FakeSonarQube, req: Request) -> None:
    """Updates a portfolio name and description"""
    p = _portfolio(fake, require(req, "key"))
    for field_name in ("name", "description"):
        if field_name in req.params:
            p[field_name] = req.params[field_name]


@route("POST", "/api/views/delete", editions=_EE)
def views_delete(fake: FakeSonarQube, req: Request) -> None:
    """Deletes a portfolio and its sub portfolios"""
    key = _portfolio(fake, require(req, "key"))["key"]
    for k in [k for k, p in fake.store.portfolios.items() if p["parent"] == key]:
        fake.store.portfolios.pop(k, None)
    fake.store.portfolios.pop(key, None)
    fake.store.perms.pop(key, None)
    for p in fake.store.portfolios.values():
        p["refs"] = [r for r in p["refs"] if r != key]


@route("POST", "/api/views/refresh", editions=_EE)
def views_refresh(fake: FakeSonarQube, req: Request) -> None:
    """Recomputes a portfolio (nothing to do)"""
    if "key" in req.params:
        _portfolio(fake, req.params["key"])


def _set_mode(fake: FakeSonarQube, req: Request, mode: str, **extra: Any) -> None:
    p = _portfolio(fake, require(req, "portfolio"))
    p["mode"] = mode
    if mode != "MANUAL":
        p["projects"] = {}
    p["branch"] = req.params.get("branch")
    p.update(extra)


@route("POST", "/api/views/set_manual_mode", editions=_EE)
def views_set_manual_mode(fake: FakeSonarQube, req: Request) -> None:
    """Selects projects manually"""
    _set_mode(fake, req, "MANUAL")


@route("POST", "/api/views/set_none_mode", editions=_EE)
def views_set_none_mode(fake: FakeSonarQube, req: Request) -> None:
    """No project selection"""
    _set_mode(fake, req, "NONE")


@route("POST", "/api/views/set_tags_mode", editions=_EE)
def views_set_tags_mode(fake: FakeSonarQube, req: Request) -> None:
    """Selects projects by tags"""
    _set_mode(fake, req, "TAGS", tags=[t for t in require(req, "tags").split(",") if t])


@route("POST", "/api/views/set_regexp_mode", editions=_EE)
def views_set_regexp_mode(fake: FakeSonarQube, req: Request) -> None:
    """Selects projects by regexp on their key"""
    _set_mode(fake, req, "REGEXP", regexp=require(req, "regexp"))


@route("POST", "/api/views/set_remaining_projects_mode", editions=_EE)
def views_set_rest_mode(fake: FakeSonarQube, req: Request) -> None:
    """Selects all the projects not selected elsewhere"""
    _set_mode(fake, req, "REST")


@route("POST", "/api/views/add_project", editions=_EE)
def views_add_project(fake: FakeSonarQube, req: Request) -> None:
    """Adds the main branch of a project to a manual mode portfolio"""
    p, project = _portfolio(fake, require(req, "key")), require(req, "project")
    _main_branch(fake, project)
    if p["mode"] != "MANUAL":
        raise ApiError(400, "Portfolio must be in manual selection mode")
    p["projects"].setdefault(project, set())


@route("POST", "/api/views/add_project_branch", editions=_EE)
def views_add_project_branch(fake: FakeSonarQube, req: Request) -> None:
    """Adds a project branch to a manual mode portfolio"""
    p, project, branch = _portfolio(fake, require(req, "key")), require(req, "project"), require(req, "branch")
    _check_branch(fake, project, branch)
    p["projects"].setdefault(project, set()).add(branch)


@route("POST", "/api/views/add_application", editions=_EE)
def views_add_application(fake: FakeSonarQube, req: Request) -> None:
    """Adds an application to a portfolio"""
    p, app = _portfolio(fake, require(req, "portfolio")), _app(fake, require(req, "application"))
    p["apps"].setdefault(app["key"], set())


@route("POST", "/api/views/add_application_branch", editions=_EE)
def views_add_application_branch(fake: FakeSonarQube, req: Request) -> None:
    """Adds an application branch to a portfolio"""
    p, app, branch = _portfolio(fake, require(req, "portfolio")), _app(fake, require(req, "application")), require(req, "branch")
    if branch not in app["branches"]:
        raise ApiError(404, f"Application '{app['key']}' has no branch '{branch}'")
    p["apps"].setdefault(app["key"], set()).add(branch)


@route("POST", "/api/views/add_portfolio", editions=_EE)
def views_add_portfolio(fake: FakeSonarQube, req: Request) -> None:
    """Adds a reference to another portfolio as a sub portfolio"""
    p, ref = _portfolio(fake, require(req, "portfolio")), _portfolio(fake, require(req, "reference"))
    if ref["key"] not in p["refs"]:
        p["refs"].append(ref["key"])


@route("GET", "/api/views/projects_status", editions=_EE)
def views_projects_status(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Projects of a portfolio"""
    p = _portfolio(fake, require(req, "portfolio"))
    return {"projects": [{"refKey": k, "key": k, "name": fake.store.projects[k]["name"]} for k in _selected_projects(fake, p)]}


@route("GET", "/api/measures/component_tree", editions=_EE)
def measures_component_tree(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Component tree of a portfolio or application (the projects, with an ncloc measure)"""
    key = require(req, "component")
    if key in fake.store.portfolios:
        projects = _selected_projects(fake, fake.store.portfolios[key])
    elif key in fake.store.applications:
        projects = sorted(next(b for b in fake.store.applications[key]["branches"].values() if b["isMain"])["projects"])
    else:
        raise ApiError(404, f"Component key '{key}' not found")
    comps = [
        {"key": k, "name": fake.store.projects[k]["name"], "qualifier": "TRK", "measures": [{"metric": "ncloc", "value": "1000"}]} for k in projects
    ]
    return paginate(req, "components", comps) | {"baseComponent": {"key": key, "measures": [{"metric": "ncloc", "value": str(1000 * len(comps))}]}}
