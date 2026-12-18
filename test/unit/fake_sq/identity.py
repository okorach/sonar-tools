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
"""Fake users, groups, user tokens, webhooks APIs (API v1 before SonarQube 10.4, API v2 from 10.4), and their initial data"""

from __future__ import annotations

import uuid
from typing import Any

from .routes import paginate, require
from .server import ApiError, FakeSonarQube, Request, route, seeder

V2 = (10, 4, 0)  #: Version from which users and groups are managed with the v2 API
ADMIN_GROUP = "sonar-administrators"
DEFAULT_GROUP = "sonar-users"


def _new_id() -> str:
    return str(uuid.uuid4())


def _new_group(fake: FakeSonarQube, name: str, description: str = "", default: bool = False) -> dict[str, Any]:
    group = {"id": _new_id(), "name": name, "description": description, "default": default, "managed": False}
    fake.store.groups[name] = group
    return group


def _new_user(
    fake: FakeSonarQube, login: str, name: str, email: str | None = None, local: bool = True, scm: list[str] | None = None
) -> dict[str, Any]:
    user = {
        "id": _new_id(),
        "login": login,
        "name": name,
        "active": True,
        "local": local,
        "email": email,
        "scmAccounts": scm or [],
        "externalProvider": "sonarqube" if local else "github",
        "externalLogin": login,
        "managed": False,
        "groups": {DEFAULT_GROUP},
        "lastConnectionDate": "2026-01-01T10:00:00+0000",
    }
    fake.store.users[login] = user
    return user


@seeder
def seed_identity(fake: FakeSonarQube) -> None:
    """The admin user and the default groups"""
    _new_group(fake, ADMIN_GROUP, "System administrators")
    _new_group(fake, DEFAULT_GROUP, "Every authenticated user automatically belongs to this group", default=True)
    _new_user(fake, "admin", "Administrator")["groups"] = {ADMIN_GROUP, DEFAULT_GROUP}
    fake.store.user_tokens["admin"] = {}
    for group in ("quality-managers", "tech-leads", "language-experts", "security-auditors", "developers"):
        _new_group(fake, group, f"The {group} group")
    for login, name in (("olivier", "Olivier"), ("michal", "Michal"), ("alice", "Alice Martin"), ("bob", "Bob Smith"), ("carol", "Carol White")):
        _new_user(fake, login, name, f"{login}@example.com")
    _new_webhook(fake, "Jenkins", "https://my.jenkins.server/sonar-webhook/", latest_delivery_ok=False)


# ----- Users -----


def _user(fake: FakeSonarQube, login: str) -> dict[str, Any]:
    if login not in fake.store.users or not fake.store.users[login]["active"]:
        raise ApiError(404, f"User '{login}' not found")
    return fake.store.users[login]


def _user_by_id(fake: FakeSonarQube, user_id: str) -> dict[str, Any]:
    for user in fake.store.users.values():
        if user["id"] == user_id:
            return user
    raise ApiError(404, f"User '{user_id}' not found")


def _user_json(fake: FakeSonarQube, user: dict[str, Any], v2: bool) -> dict[str, Any]:
    data = {k: v for k, v in user.items() if k not in ("groups",)}
    if v2:
        return data | {"sonarQubeLastConnectionDate": user["lastConnectionDate"], "sonarLintLastConnectionDate": None}
    return data | {"groups": sorted(user["groups"]), "tokensCount": len(fake.store.user_tokens.get(user["login"], {}))}


def _filter_users(fake: FakeSonarQube, req: Request, active: bool = True) -> list[dict[str, Any]]:
    q = req.params.get("q", "").lower()
    users = [u for u in fake.store.users.values() if u["active"] == active]
    users = [u for u in users if q in u["login"].lower() or q in u["name"].lower()]
    if "ids" in req.params:
        ids = req.params["ids"].split(",")
        users = [u for u in users if u["id"] in ids]
    return sorted(users, key=lambda u: u["login"])


@route("POST", "/api/users/create", until=V2)
def users_create(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Creates a user (API v1)"""
    login = require(req, "login")
    if login in fake.store.users and fake.store.users[login]["active"]:
        raise ApiError(400, f"An active user with login '{login}' already exists")
    user = _new_user(fake, login, require(req, "name"), req.params.get("email"), req.params.get("local", "true") == "true")
    return {"user": _user_json(fake, user, False)}


@route("GET", "/api/users/search", until=V2)
def users_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Searches users (API v1)"""
    users = _filter_users(fake, req, active=req.params.get("deactivated") != "true")
    return paginate(req, "users", [_user_json(fake, u, False) for u in users])


@route("POST", "/api/users/update", until=V2)
def users_update(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Updates a user (API v1)"""
    user = _user(fake, require(req, "login"))
    for k in ("name", "email"):
        if k in req.params:
            user[k] = req.params[k]
    if "scmAccount" in req.params:
        user["scmAccounts"] = req.params["scmAccount"].split(",")
    return {"user": _user_json(fake, user, False)}


@route("POST", "/api/users/update_login", until=V2)
def users_update_login(fake: FakeSonarQube, req: Request) -> None:
    """Changes the login of a user (API v1)"""
    user = _user(fake, require(req, "login"))
    new_login = require(req, "newLogin")
    del fake.store.users[user["login"]]
    user["login"] = new_login
    fake.store.users[new_login] = user


@route("POST", "/api/users/deactivate", until=V2)
def users_deactivate(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Deactivates a user (API v1)"""
    user = _user(fake, require(req, "login"))
    user["active"] = False
    return {"user": _user_json(fake, user, False)}


@route("GET", "/api/users/groups", until=V2)
def users_groups(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Groups of a user (API v1)"""
    user = _user(fake, require(req, "login"))
    selected = req.params.get("selected", "selected")
    q = req.params.get("q", "").lower()
    groups = [
        {"id": g["id"], "name": g["name"], "description": g["description"], "selected": g["name"] in user["groups"], "default": g["default"]}
        for g in fake.store.groups.values()
        if q in g["name"].lower()
    ]
    if selected == "selected":
        groups = [g for g in groups if g["selected"]]
    elif selected == "deselected":
        groups = [g for g in groups if not g["selected"]]
    return paginate(req, "groups", groups)


@route("POST", "/api/v2/users-management/users", since=V2)
def v2_users_create(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Creates a user (API v2)"""
    body = req.body or {}
    login = body.get("login")
    if not login:
        raise ApiError(400, "login is mandatory")
    if login in fake.store.users and fake.store.users[login]["active"]:
        raise ApiError(400, f"An active user with login '{login}' already exists")
    user = _new_user(fake, login, body.get("name", login), body.get("email"), body.get("local", True), body.get("scmAccounts"))
    return _user_json(fake, user, True)


@route("GET", "/api/v2/users-management/users", since=V2)
def v2_users_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Searches users (API v2)"""
    active = req.params.get("active", "true") == "true"
    users = _filter_users(fake, req, active=active)
    if "groupId" in req.params:
        names = {g["name"] for g in fake.store.groups.values() if g["id"] == req.params["groupId"]}
        users = [u for u in users if u["groups"] & names]
    return paginate(req, "users", [_user_json(fake, u, True) for u in users], v2=True)


@route("GET", "/api/v2/users-management/users/{id}", since=V2)
def v2_users_get(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Reads a user (API v2)"""
    return _user_json(fake, _user_by_id(fake, req.path_params["id"]), True)


@route("PATCH", "/api/v2/users-management/users/{id}", since=V2)
def v2_users_update(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Updates a user (API v2)"""
    user = _user_by_id(fake, req.path_params["id"])
    body = req.body or {}
    new_login = body.get("login")
    for k in ("name", "email", "scmAccounts"):
        if k in body:
            user[k] = body[k]
    if new_login and new_login != user["login"]:
        del fake.store.users[user["login"]]
        user["login"] = new_login
        fake.store.users[new_login] = user
    return _user_json(fake, user, True)


@route("DELETE", "/api/v2/users-management/users/{id}", since=V2)
def v2_users_delete(fake: FakeSonarQube, req: Request) -> None:
    """Deactivates a user (API v2)"""
    _user_by_id(fake, req.path_params["id"])["active"] = False


# ----- Groups -----


def _group(fake: FakeSonarQube, name: str) -> dict[str, Any]:
    if name not in fake.store.groups:
        raise ApiError(404, f"No group with name '{name}'")
    return fake.store.groups[name]


def _group_by_id(fake: FakeSonarQube, group_id: str) -> dict[str, Any]:
    for group in fake.store.groups.values():
        if group["id"] == group_id:
            return group
    raise ApiError(404, f"Group '{group_id}' not found")


def _group_json(fake: FakeSonarQube, group: dict[str, Any]) -> dict[str, Any]:
    members = sum(1 for u in fake.store.users.values() if group["name"] in u["groups"] and u["active"])
    return {"id": group["id"], "name": group["name"], "description": group["description"], "default": group["default"], "membersCount": members}


def _create_group(fake: FakeSonarQube, name: str, description: str) -> dict[str, Any]:
    if name in fake.store.groups:
        raise ApiError(400, f"Group '{name}' already exists")
    return _new_group(fake, name, description)


def _rename_group(fake: FakeSonarQube, group: dict[str, Any], name: str | None, description: str | None) -> None:
    if description is not None:
        group["description"] = description
    if name and name != group["name"]:
        if name in fake.store.groups:
            raise ApiError(400, f"Group '{name}' already exists")
        for user in fake.store.users.values():
            if group["name"] in user["groups"]:
                user["groups"].remove(group["name"])
                user["groups"].add(name)
        del fake.store.groups[group["name"]]
        group["name"] = name
        fake.store.groups[name] = group


@route("POST", "/api/user_groups/create", until=V2)
def groups_create(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Creates a group (API v1)"""
    return {"group": _group_json(fake, _create_group(fake, require(req, "name"), req.params.get("description", "")))}


@route("GET", "/api/user_groups/search", until=V2)
def groups_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Searches groups (API v1)"""
    q = req.params.get("q", "").lower()
    groups = [_group_json(fake, g) for g in sorted(fake.store.groups.values(), key=lambda g: g["name"]) if q in g["name"].lower()]
    return paginate(req, "groups", groups)


@route("POST", "/api/user_groups/update", until=V2)
def groups_update(fake: FakeSonarQube, req: Request) -> None:
    """Updates a group (API v1)"""
    _rename_group(fake, _group(fake, require(req, "currentName")), req.params.get("name"), req.params.get("description"))


@route("POST", "/api/user_groups/delete", until=V2)
def groups_delete(fake: FakeSonarQube, req: Request) -> None:
    """Deletes a group (API v1)"""
    group = _group(fake, require(req, "name"))
    if group["default"]:
        raise ApiError(400, f"Default group '{group['name']}' cannot be used to perform this action")
    del fake.store.groups[group["name"]]
    for user in fake.store.users.values():
        user["groups"].discard(group["name"])


@route("GET", "/api/user_groups/users", until=V2)
def groups_users(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Members of a group (API v1)"""
    name = _group(fake, require(req, "name"))["name"]
    members = [
        {"login": u["login"], "name": u["name"], "selected": True}
        for u in sorted(fake.store.users.values(), key=lambda u: u["login"])
        if name in u["groups"] and u["active"]
    ]
    return paginate(req, "users", members)


@route("POST", "/api/user_groups/add_user", until=V2)
def groups_add_user(fake: FakeSonarQube, req: Request) -> None:
    """Adds a user to a group (API v1)"""
    _group(fake, require(req, "name"))
    _user(fake, require(req, "login"))["groups"].add(req.params["name"])


@route("POST", "/api/user_groups/remove_user", until=V2)
def groups_remove_user(fake: FakeSonarQube, req: Request) -> None:
    """Removes a user from a group (API v1)"""
    _group(fake, require(req, "name"))
    _user(fake, require(req, "login"))["groups"].discard(req.params["name"])


@route("POST", "/api/v2/authorizations/groups", since=V2)
def v2_groups_create(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Creates a group (API v2)"""
    body = req.body or {}
    if not body.get("name"):
        raise ApiError(400, "name is mandatory")
    return _group_json(fake, _create_group(fake, body["name"], body.get("description", "")))


@route("GET", "/api/v2/authorizations/groups", since=V2)
def v2_groups_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Searches groups (API v2)"""
    q = req.params.get("q", "").lower()
    groups = sorted(fake.store.groups.values(), key=lambda g: g["name"])
    if "userId" in req.params:
        login = _user_by_id(fake, req.params["userId"])["login"]
        groups = [g for g in groups if g["name"] in fake.store.users[login]["groups"]]
    return paginate(req, "groups", [_group_json(fake, g) for g in groups if q in g["name"].lower()], v2=True)


@route("GET", "/api/v2/authorizations/groups/{id}", since=V2)
def v2_groups_get(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Reads a group (API v2)"""
    return _group_json(fake, _group_by_id(fake, req.path_params["id"]))


@route("PATCH", "/api/v2/authorizations/groups/{id}", since=V2)
def v2_groups_update(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Updates a group (API v2)"""
    group = _group_by_id(fake, req.path_params["id"])
    body = req.body or {}
    _rename_group(fake, group, body.get("name"), body.get("description"))
    return _group_json(fake, group)


@route("DELETE", "/api/v2/authorizations/groups/{id}", since=V2)
def v2_groups_delete(fake: FakeSonarQube, req: Request) -> None:
    """Deletes a group (API v2)"""
    group = _group_by_id(fake, req.path_params["id"])
    if group["default"]:
        raise ApiError(400, f"Default group '{group['name']}' cannot be used to perform this action")
    del fake.store.groups[group["name"]]
    for user in fake.store.users.values():
        user["groups"].discard(group["name"])


def _membership_id(user: dict[str, Any], group: dict[str, Any]) -> str:
    return f"{user['id']}|{group['id']}"


@route("GET", "/api/v2/authorizations/group-memberships", since=V2)
def v2_memberships_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Group memberships (API v2)"""
    items = []
    for user in sorted(fake.store.users.values(), key=lambda u: u["login"]):
        for gname in sorted(user["groups"]):
            group = fake.store.groups[gname]
            if req.params.get("userId") in (None, user["id"]) and req.params.get("groupId") in (None, group["id"]) and user["active"]:
                items.append({"id": _membership_id(user, group), "userId": user["id"], "groupId": group["id"]})
    return paginate(req, "groupMemberships", items, v2=True)


@route("POST", "/api/v2/authorizations/group-memberships", since=V2)
def v2_memberships_create(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Adds a user to a group (API v2)"""
    body = req.body or {}
    user, group = _user_by_id(fake, body.get("userId", "")), _group_by_id(fake, body.get("groupId", ""))
    user["groups"].add(group["name"])
    return {"id": _membership_id(user, group), "userId": user["id"], "groupId": group["id"]}


@route("DELETE", "/api/v2/authorizations/group-memberships/{id}", since=V2)
def v2_memberships_delete(fake: FakeSonarQube, req: Request) -> None:
    """Removes a user from a group (API v2)"""
    user_id, _, group_id = req.path_params["id"].partition("|")
    _user_by_id(fake, user_id)["groups"].discard(_group_by_id(fake, group_id)["name"])


# ----- User tokens -----


@route("POST", "/api/user_tokens/generate")
def tokens_generate(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Generates a user token"""
    login = req.params.get("login", "admin")
    _user(fake, login)
    name = require(req, "name")
    tokens = fake.store.user_tokens.setdefault(login, {})
    if name in tokens:
        raise ApiError(400, f"A user token for login '{login}' and name '{name}' already exists")
    tokens[name] = {"name": name, "createdAt": "2026-01-01T10:00:00+0000", "type": req.params.get("type", "USER_TOKEN")}
    return {"login": login, "token": f"squ_{uuid.uuid4().hex}", **tokens[name]}


@route("POST", "/api/user_tokens/revoke")
def tokens_revoke(fake: FakeSonarQube, req: Request) -> None:
    """Revokes a user token"""
    tokens = fake.store.user_tokens.setdefault(req.params.get("login", "admin"), {})
    tokens.pop(require(req, "name"), None)


@route("GET", "/api/user_tokens/search")
def tokens_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Searches the tokens of a user"""
    login = req.params.get("login", "admin")
    _user(fake, login)
    return {"login": login, "userTokens": list(fake.store.user_tokens.get(login, {}).values())}


# ----- Webhooks -----


def _new_webhook(
    fake: FakeSonarQube, name: str, url: str, secret: str | None = None, project: str | None = None, latest_delivery_ok: bool | None = None
) -> dict[str, Any]:
    wh = {"key": f"AY{uuid.uuid4().hex[:18]}", "name": name, "url": url, "secret": secret, "project": project}
    if latest_delivery_ok is not None:
        wh["latestDelivery"] = {
            "id": _new_id(),
            "at": "2026-01-01T10:00:00+0000",
            "success": latest_delivery_ok,
            "durationMs": 10,
            "httpStatus": 200 if latest_delivery_ok else None,
        }
    fake.store.webhooks[wh["key"]] = wh
    return wh


def _webhook(fake: FakeSonarQube, key: str) -> dict[str, Any]:
    if key not in fake.store.webhooks:
        raise ApiError(404, f"Webhook '{key}' not found")
    return fake.store.webhooks[key]


def _webhook_json(wh: dict[str, Any]) -> dict[str, Any]:
    return {"key": wh["key"], "name": wh["name"], "url": wh["url"], "hasSecret": bool(wh.get("secret"))} | (
        {"latestDelivery": wh["latestDelivery"]} if "latestDelivery" in wh else {}
    )


@route("POST", "/api/webhooks/create")
def webhooks_create(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Creates a global or project webhook"""
    project, secret = req.params.get("project"), req.params.get("secret")
    if project and project not in fake.store.projects:
        raise ApiError(404, f"Project '{project}' not found")
    if secret and fake.version >= (10, 0, 0) and len(secret) < 16:
        raise ApiError(400, "Secret must be at least 16 characters long")
    wh = _new_webhook(fake, require(req, "name"), require(req, "url"), secret, project)
    return {"webhook": _webhook_json(wh)}


@route("GET", "/api/webhooks/list")
def webhooks_list(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Lists the global (or of a project) webhooks"""
    project = req.params.get("project")
    if project and project not in fake.store.projects:
        raise ApiError(404, f"Project '{project}' not found")
    return {"webhooks": [_webhook_json(w) for w in fake.store.webhooks.values() if w["project"] == project]}


@route("POST", "/api/webhooks/update")
def webhooks_update(fake: FakeSonarQube, req: Request) -> None:
    """Updates a webhook"""
    wh = _webhook(fake, require(req, "webhook"))
    for k in ("name", "url", "secret"):
        if k in req.params:
            wh[k] = req.params[k]


@route("POST", "/api/webhooks/delete")
def webhooks_delete(fake: FakeSonarQube, req: Request) -> None:
    """Deletes a webhook"""
    _webhook(fake, require(req, "webhook"))
    del fake.store.webhooks[req.params["webhook"]]
