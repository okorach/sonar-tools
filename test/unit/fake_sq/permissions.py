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
"""Fake permissions APIs: global, project, application and portfolio permissions, and permission templates"""

from __future__ import annotations

from typing import Any

from .routes import paginate, require
from .server import ApiError, FakeSonarQube, Request, route, seeder

_GLOBAL = ("admin", "gateadmin", "profileadmin", "provisioning", "scan", "applicationcreator", "portfoliocreator")
_COMPONENT = ("admin", "codeviewer", "issueadmin", "securityhotspotadmin", "scan", "user")


def _entry(fake: FakeSonarQube, key: str) -> dict[str, dict[str, set[str]]]:
    return fake.store.perms.setdefault(key, {"users": {}, "groups": {}})


def _key(fake: FakeSonarQube, req: Request) -> str:
    key = req.params.get("projectKey") or req.params.get("project") or ""
    if key and key not in fake.store.projects and key not in fake.store.applications and key not in fake.store.portfolios:
        raise ApiError(404, f"Component key '{key}' not found")
    return key


@seeder
def seed_permissions(fake: FakeSonarQube) -> None:
    """Default global permissions and permission templates"""
    glob = _entry(fake, "")
    glob["groups"]["sonar-administrators"] = {"admin", "gateadmin", "profileadmin", "provisioning", "scan"}
    glob["groups"]["sonar-users"] = set()
    glob["users"]["admin"] = {"admin"}
    for tid, name in (("default_template", "Default template"), ("tpl-test", "Test template")):
        fake.store.templates[tid] = {
            "id": tid,
            "name": name,
            "description": f"{name} description",
            "projectKeyPattern": "",
            "createdAt": "2025-01-01T00:00:00+0000",
            "updatedAt": "2025-01-01T00:00:00+0000",
            "users": {},
            "groups": {},
        }
    fake.store.default_templates.update({"TRK": "default_template", "APP": "default_template", "VW": "default_template"})


def _users_json(fake: FakeSonarQube, key: str, req: Request) -> list[dict[str, Any]]:
    wanted = req.params.get("permission")
    out = []
    for login, perms in sorted(_entry(fake, key)["users"].items()):
        if perms and wanted in (None, *perms):
            user = fake.store.users.get(login, {})
            out.append({"login": login, "name": user.get("name", login), "permissions": sorted(perms)})
    return out


def _groups_json(fake: FakeSonarQube, key: str, req: Request) -> list[dict[str, Any]]:
    wanted = req.params.get("permission")
    out = []
    for name, perms in sorted(_entry(fake, key)["groups"].items()):
        if perms and wanted in (None, *perms):
            out.append({"id": name, "name": name, "permissions": sorted(perms)})
    return out


@route("GET", "/api/permissions/users")
def permissions_users(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Users with permissions on a component or globally"""
    return paginate(req, "users", _users_json(fake, _key(fake, req), req))


@route("GET", "/api/permissions/groups")
def permissions_groups(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Groups with permissions on a component or globally"""
    return paginate(req, "groups", _groups_json(fake, _key(fake, req), req))


def _check_perm(fake: FakeSonarQube, req: Request, key: str) -> str:
    perm = require(req, "permission")
    if perm not in (_COMPONENT if key else _GLOBAL) + ("applicationcreator", "portfoliocreator"):
        raise ApiError(400, f"Value of parameter 'permission' ({perm}) must be one of: {list(_COMPONENT if key else _GLOBAL)}")
    return perm


def _target(fake: FakeSonarQube, req: Request, kind: str) -> str:
    name = require(req, "login" if kind == "users" else "groupName")
    if kind == "users" and name not in fake.store.users:
        raise ApiError(404, f"User with login '{name}' is not found")
    if kind == "groups" and name != "Anyone" and name not in fake.store.groups:
        raise ApiError(404, f"No group with name '{name}'")
    return name


def _register(kind: str, add: bool) -> None:
    @route("POST", f"/api/permissions/{'add' if add else 'remove'}_{kind[:-1]}")
    def handler(fake: FakeSonarQube, req: Request) -> None:
        key = _key(fake, req)
        perm = _check_perm(fake, req, key)
        name = _target(fake, req, kind)
        perms = _entry(fake, key)[kind].setdefault(name, set())
        perms.add(perm) if add else perms.discard(perm)

    handler.__name__ = f"permissions_{'add' if add else 'remove'}_{kind[:-1]}"


for _kind in ("users", "groups"):
    for _add in (True, False):
        _register(_kind, _add)


# ----- Templates -----


def _template(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    tid = req.params.get("templateId") or req.params.get("id")
    if tid is None and (name := req.params.get("templateName")):
        tid = next((t["id"] for t in fake.store.templates.values() if t["name"] == name), None)
    if tid not in fake.store.templates:
        raise ApiError(404, f"Permission template with id '{tid}' is not found")
    return fake.store.templates[tid]


@route("GET", "/api/permissions/search_templates")
def permissions_search_templates(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Permission templates and the default templates"""
    q = req.params.get("q", "").lower()
    templates = []
    for t in fake.store.templates.values():
        if q in t["name"].lower():
            counts = [
                {
                    "key": p,
                    "usersCount": sum(p in v for v in t["users"].values()),
                    "groupsCount": sum(p in v for v in t["groups"].values()),
                    "withGroupAnyone": False,
                }
                for p in _COMPONENT
            ]
            templates.append({k: v for k, v in t.items() if k not in ("users", "groups")} | {"permissions": counts})
    return {
        "permissionTemplates": templates,
        "defaultTemplates": [{"templateId": tid, "qualifier": q} for q, tid in fake.store.default_templates.items()],
        "permissions": [{"key": p, "name": p, "description": p} for p in _COMPONENT],
    }


@route("POST", "/api/permissions/create_template")
def permissions_create_template(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Creates a permission template"""
    name = require(req, "name")
    if any(t["name"] == name for t in fake.store.templates.values()):
        raise ApiError(400, f"A template with the name '{name}' already exists (case insensitive).")
    tid = f"tpl-{fake.store.next_id()}"
    t = {
        "id": tid,
        "name": name,
        "description": req.params.get("description", ""),
        "projectKeyPattern": req.params.get("projectKeyPattern", ""),
        "createdAt": "2026-01-01T00:00:00+0000",
        "updatedAt": "2026-01-01T00:00:00+0000",
        "users": {},
        "groups": {},
    }
    fake.store.templates[tid] = t
    return {"permissionTemplate": {k: v for k, v in t.items() if k not in ("users", "groups")}}


@route("POST", "/api/permissions/update_template")
def permissions_update_template(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Updates a permission template"""
    t = _template(fake, req)
    for field_name in ("name", "description", "projectKeyPattern"):
        if field_name in req.params:
            t[field_name] = req.params[field_name]
    return {"permissionTemplate": {k: v for k, v in t.items() if k not in ("users", "groups")}}


@route("POST", "/api/permissions/delete_template")
def permissions_delete_template(fake: FakeSonarQube, req: Request) -> None:
    """Deletes a permission template"""
    del fake.store.templates[_template(fake, req)["id"]]


@route("POST", "/api/permissions/set_default_template")
def permissions_set_default_template(fake: FakeSonarQube, req: Request) -> None:
    """Sets the default template of a qualifier"""
    fake.store.default_templates[req.params.get("qualifier", "TRK")] = _template(fake, req)["id"]


@route("GET", "/api/permissions/template_users")
def permissions_template_users(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Users with permissions in a template"""
    t = _template(fake, req)
    perm = req.params.get("permission")
    users = [
        {"login": u, "name": fake.store.users.get(u, {}).get("name", u), "permissions": sorted(p)}
        for u, p in sorted(t["users"].items())
        if p and perm in (None, *p)
    ]
    return paginate(req, "users", users)


@route("GET", "/api/permissions/template_groups")
def permissions_template_groups(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Groups with permissions in a template"""
    t = _template(fake, req)
    perm = req.params.get("permission")
    groups = [{"id": g, "name": g, "permissions": sorted(p)} for g, p in sorted(t["groups"].items()) if p and perm in (None, *p)]
    return paginate(req, "groups", groups)


def _register_template(kind: str, add: bool) -> None:
    @route("POST", f"/api/permissions/{'add' if add else 'remove'}_{kind[:-1]}_{'to' if add else 'from'}_template")
    def handler(fake: FakeSonarQube, req: Request) -> None:
        t = _template(fake, req)
        perm = require(req, "permission")
        name = _target(fake, req, kind)
        perms = t[kind].setdefault(name, set())
        perms.add(perm) if add else perms.discard(perm)

    handler.__name__ = f"template_{'add' if add else 'remove'}_{kind[:-1]}"


for _kind in ("users", "groups"):
    for _add in (True, False):
        _register_template(_kind, _add)
