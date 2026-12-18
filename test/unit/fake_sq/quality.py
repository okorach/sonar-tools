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
"""Fake quality gates and quality profiles APIs, and their initial data"""

from __future__ import annotations

from typing import Any

from .routes import paginate, require
from .server import ApiError, FakeSonarQube, Request, route, seeder

MQR_INTRO_VERSION = (10, 2, 0)
_ALL_LANGUAGES = {
    "java": "Java",
    "js": "JavaScript",
    "ts": "TypeScript",
    "py": "Python",
    "cs": "C#",
    "php": "PHP",
    "web": "HTML",
    "xml": "XML",
    "css": "CSS",
    "go": "Go",
    "kotlin": "Kotlin",
    "scala": "Scala",
    "ruby": "Ruby",
    "swift": "Swift",
    "cpp": "C++",
    "c": "C",
    "objc": "Objective-C",
    "vbnet": "VB.NET",
    "json": "JSON",
    "yaml": "YAML",
    "docker": "Docker",
    "terraform": "Terraform",
    "cloudformation": "CloudFormation",
    "kubernetes": "Kubernetes",
    "azureresourcemanager": "AzureResourceManager",
    "secrets": "Secrets",
    "apex": "Apex",
    "abap": "ABAP",
    "plsql": "PL/SQL",
    "rpg": "RPG",
    "cobol": "COBOL",
    "vb": "Visual Basic",
    "pli": "PL/I",
}
_PERCENT_ERROR = "error"


def _sonar_way_conditions(fake: FakeSonarQube) -> list[tuple[str, str, str]]:
    """The conditions of the built-in Sonar way quality gate, which depend on the version"""
    if fake.version < MQR_INTRO_VERSION:
        return [
            ("new_security_hotspots_reviewed", "LT", "100"),
            ("new_reliability_rating", "GT", "1"),
            ("new_security_rating", "GT", "1"),
            ("new_maintainability_rating", "GT", "1"),
            ("new_coverage", "LT", "80"),
            ("new_duplicated_lines_density", "GT", "3"),
        ]
    return [
        ("new_security_hotspots_reviewed", "LT", "100"),
        ("new_software_quality_reliability_rating", "GT", "1"),
        ("new_software_quality_security_rating", "GT", "1"),
        ("new_software_quality_maintainability_rating", "GT", "1"),
        ("new_coverage", "LT", "80"),
        ("new_duplicated_lines_density", "GT", "3"),
    ]


def _add_conditions(fake: FakeSonarQube, qg: dict[str, Any], conds: list[tuple[str, str, str]]) -> None:
    for metric, op, error in conds:
        qg["conditions"].append({"id": f"cond-{fake.store.next_id()}", "metric": metric, "op": op, "error": error})


def _new_qg(fake: FakeSonarQube, name: str, built_in: bool = False, conds: list[tuple[str, str, str]] | None = None) -> dict[str, Any]:
    qg: dict[str, Any] = {"name": name, "isBuiltIn": built_in, "conditions": []}
    _add_conditions(fake, qg, _sonar_way_conditions(fake) if conds is None else conds)
    fake.store.quality_gates[name] = qg
    return qg


def _new_qp(
    fake: FakeSonarQube, name: str, language: str, built_in: bool = False, parent: str | None = None, default: bool = False
) -> dict[str, Any]:
    key = f"AU-{fake.store.next_id():08d}"
    qp = {
        "key": key,
        "name": name,
        "language": language,
        "languageName": fake.store.languages[language],
        "isBuiltIn": built_in,
        "isDefault": default,
        "parentName": parent,
        "rules": {},  #: rule key -> {"severity": ..., "params": ...}
        "projects": set(),
    }
    fake.store.quality_profiles[key] = qp
    return qp


@seeder
def seed_quality(fake: FakeSonarQube) -> None:
    """Built-in quality gates and profiles, and a few user-defined ones"""
    fake.store.languages.update(_ALL_LANGUAGES)
    _new_qg(fake, "Sonar way", built_in=True)["isDefault"] = True
    _new_qg(fake, "Sonar way for AI Code", built_in=True)
    _new_qg(fake, "Sonar way for AI Code Assurance", built_in=True)
    _new_qg(fake, "TEST")
    _new_qg(fake, "Strict gate", conds=[("new_coverage", "LT", "90"), ("new_violations", "GT", "0")])
    for lang in _ALL_LANGUAGES:
        _new_qp(fake, "Sonar way", lang, built_in=True, default=True)
    _new_qp(fake, "TEST", "py", parent="Sonar way")


# ----- Quality gates -----


def _qg(fake: FakeSonarQube, name: str) -> dict[str, Any]:
    if name not in fake.store.quality_gates:
        raise ApiError(404, f"No quality gate has been found for name {name}")
    return fake.store.quality_gates[name]


def _qg_json(qg: dict[str, Any]) -> dict[str, Any]:
    return {
        "name": qg["name"],
        "isDefault": qg.get("isDefault", False),
        "isBuiltIn": qg["isBuiltIn"],
        "actions": {"rename": not qg["isBuiltIn"], "copy": True, "delete": not qg["isBuiltIn"], "manageConditions": not qg["isBuiltIn"]},
    }


@route("GET", "/api/qualitygates/list")
def qg_list(fake: FakeSonarQube, _: Request) -> dict[str, Any]:
    """Lists quality gates"""
    gates = [_qg_json(qg) for qg in fake.store.quality_gates.values()]
    default = next((qg["name"] for qg in fake.store.quality_gates.values() if qg.get("isDefault")), None)
    return {"qualitygates": gates, "default": default, "actions": {"create": True}}


@route("GET", "/api/qualitygates/show")
def qg_show(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Shows a quality gate and its conditions"""
    qg = _qg(fake, require(req, "name"))
    return _qg_json(qg) | {"conditions": list(qg["conditions"])}


@route("POST", "/api/qualitygates/create")
def qg_create(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Creates a quality gate, initialized with the conditions of Sonar way"""
    name = require(req, "name")
    if name in fake.store.quality_gates:
        raise ApiError(400, f"Name has already been taken: {name}")
    return _qg_json(_new_qg(fake, name))


@route("POST", "/api/qualitygates/destroy")
def qg_destroy(fake: FakeSonarQube, req: Request) -> None:
    """Deletes a quality gate"""
    qg = _qg(fake, require(req, "name"))
    if qg["isBuiltIn"]:
        raise ApiError(400, "Operation forbidden for built-in Quality Gate")
    if qg.get("isDefault"):
        raise ApiError(400, "The default quality gate cannot be removed")
    del fake.store.quality_gates[qg["name"]]


@route("POST", "/api/qualitygates/rename")
def qg_rename(fake: FakeSonarQube, req: Request) -> None:
    """Renames a quality gate"""
    qg = _qg(fake, req.params.get("currentName", req.params.get("id", "")))
    new_name = require(req, "name")
    if new_name in fake.store.quality_gates:
        raise ApiError(400, f"Name has already been taken: {new_name}")
    del fake.store.quality_gates[qg["name"]]
    qg["name"] = new_name
    fake.store.quality_gates[new_name] = qg


@route("POST", "/api/qualitygates/copy")
def qg_copy(fake: FakeSonarQube, req: Request) -> None:
    """Copies a quality gate"""
    src = _qg(fake, require(req, "sourceName"))
    name = require(req, "name")
    if name in fake.store.quality_gates:
        raise ApiError(400, f"Name has already been taken: {name}")
    new = _new_qg(fake, name, conds=[])
    _add_conditions(fake, new, [(c["metric"], c["op"], c["error"]) for c in src["conditions"]])


@route("POST", "/api/qualitygates/set_as_default")
def qg_set_as_default(fake: FakeSonarQube, req: Request) -> None:
    """Sets the default quality gate"""
    qg = _qg(fake, require(req, "name"))
    for other in fake.store.quality_gates.values():
        other["isDefault"] = False
    qg["isDefault"] = True


@route("POST", "/api/qualitygates/create_condition")
def qg_create_condition(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Adds a condition to a quality gate"""
    qg = _qg(fake, require(req, "gateName"))
    if qg["isBuiltIn"]:
        raise ApiError(400, "Operation forbidden for built-in Quality Gate")
    metric, op, error = require(req, "metric"), require(req, "op"), require(req, "error")
    if any(c["metric"] == metric for c in qg["conditions"]):
        raise ApiError(400, f"Condition on metric '{metric}' already exists.")
    _add_conditions(fake, qg, [(metric, op, error)])
    return qg["conditions"][-1]


@route("POST", "/api/qualitygates/delete_condition")
def qg_delete_condition(fake: FakeSonarQube, req: Request) -> None:
    """Removes a condition from a quality gate"""
    cond_id = require(req, "id")
    for qg in fake.store.quality_gates.values():
        for cond in qg["conditions"]:
            if cond["id"] == cond_id:
                qg["conditions"].remove(cond)
                return
    raise ApiError(404, f"Condition '{cond_id}' not found")


@route("GET", "/api/qualitygates/search")
def qg_search_projects(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Projects using a quality gate (none are explicitly associated in the fake)"""
    _qg(fake, require(req, "gateName"))
    return paginate(req, "results", [])


def _perm_entry(fake: FakeSonarQube, gate: str) -> dict[str, set[str]]:
    _qg(fake, gate)
    return fake.store.permissions.setdefault(f"qg:{gate}", {"users": set(), "groups": set()})


@route("GET", "/api/qualitygates/search_users")
def qg_search_users(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Users allowed to edit a quality gate"""
    return paginate(req, "users", [{"login": u, "name": u} for u in sorted(_perm_entry(fake, require(req, "gateName"))["users"])])


@route("GET", "/api/qualitygates/search_groups")
def qg_search_groups(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Groups allowed to edit a quality gate"""
    return paginate(req, "groups", [{"name": g} for g in sorted(_perm_entry(fake, require(req, "gateName"))["groups"])])


@route("POST", "/api/qualitygates/add_user")
def qg_add_user(fake: FakeSonarQube, req: Request) -> None:
    """Allows a user to edit a quality gate"""
    _perm_entry(fake, require(req, "gateName"))["users"].add(require(req, "login"))


@route("POST", "/api/qualitygates/remove_user")
def qg_remove_user(fake: FakeSonarQube, req: Request) -> None:
    """Disallows a user to edit a quality gate"""
    _perm_entry(fake, require(req, "gateName"))["users"].discard(require(req, "login"))


@route("POST", "/api/qualitygates/add_group")
def qg_add_group(fake: FakeSonarQube, req: Request) -> None:
    """Allows a group to edit a quality gate"""
    _perm_entry(fake, require(req, "gateName"))["groups"].add(require(req, "groupName"))


@route("POST", "/api/qualitygates/remove_group")
def qg_remove_group(fake: FakeSonarQube, req: Request) -> None:
    """Disallows a group to edit a quality gate"""
    _perm_entry(fake, require(req, "gateName"))["groups"].discard(require(req, "groupName"))


# ----- Quality profiles -----


def _qp_json(fake: FakeSonarQube, qp: dict[str, Any]) -> dict[str, Any]:
    data = {k: v for k, v in qp.items() if k not in ("rules", "projects", "parentName")}
    data |= {"isInherited": qp["parentName"] is not None, "activeRuleCount": len(qp["rules"]), "activeDeprecatedRuleCount": 0}
    data |= {"rulesUpdatedAt": "2026-01-01T00:00:00+0000", "actions": {"edit": not qp["isBuiltIn"], "copy": True, "setAsDefault": True}}
    if qp["parentName"]:
        parent = next(p for p in fake.store.quality_profiles.values() if p["name"] == qp["parentName"] and p["language"] == qp["language"])
        data |= {"parentKey": parent["key"], "parentName": parent["name"]}
    return data


def _find_qp(fake: FakeSonarQube, name: str, language: str) -> dict[str, Any]:
    for qp in fake.store.quality_profiles.values():
        if qp["name"] == name and qp["language"] == language:
            return qp
    raise ApiError(404, f"Quality Profile for language '{language}' and name '{name}' does not exist")


@route("GET", "/api/qualityprofiles/search")
def qp_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Searches quality profiles"""
    profiles = [
        qp
        for qp in fake.store.quality_profiles.values()
        if req.params.get("language") in (None, qp["language"])
        and req.params.get("qualityProfile") in (None, qp["name"])
        and (req.params.get("defaults") != "true" or qp["isDefault"])
    ]
    return {"profiles": [_qp_json(fake, qp) for qp in profiles], "actions": {"create": True}}


@route("POST", "/api/qualityprofiles/create")
def qp_create(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Creates a quality profile"""
    name, language = require(req, "name"), require(req, "language")
    if language not in fake.store.languages:
        raise ApiError(400, f"Language '{language}' does not exist")
    if any(qp["name"] == name and qp["language"] == language for qp in fake.store.quality_profiles.values()):
        raise ApiError(400, f"Quality profile already exists: {name}")
    return {"profile": _qp_json(fake, _new_qp(fake, name, language)), "warnings": []}


@route("POST", "/api/qualityprofiles/delete")
def qp_delete(fake: FakeSonarQube, req: Request) -> None:
    """Deletes a quality profile"""
    qp = _find_qp(fake, require(req, "qualityProfile"), require(req, "language"))
    if qp["isBuiltIn"]:
        raise ApiError(400, "Operation forbidden for built-in Quality Profile")
    if qp["isDefault"]:
        raise ApiError(400, f"Cannot delete the default quality profile: {qp['name']}")
    del fake.store.quality_profiles[qp["key"]]
    for child in fake.store.quality_profiles.values():
        if child["parentName"] == qp["name"] and child["language"] == qp["language"]:
            child["parentName"] = None


@route("POST", "/api/qualityprofiles/rename")
def qp_rename(fake: FakeSonarQube, req: Request) -> None:
    """Renames a quality profile"""
    key = require(req, "key")
    if key not in fake.store.quality_profiles:
        raise ApiError(404, f"Quality Profile with key '{key}' does not exist")
    fake.store.quality_profiles[key]["name"] = require(req, "name")


@route("POST", "/api/qualityprofiles/copy")
def qp_copy(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Copies a quality profile"""
    key = require(req, "fromKey")
    if key not in fake.store.quality_profiles:
        raise ApiError(404, f"Quality Profile with key '{key}' does not exist")
    src = fake.store.quality_profiles[key]
    new = _new_qp(fake, require(req, "toName"), src["language"], parent=src["parentName"])
    new["rules"] = {k: dict(v) for k, v in src["rules"].items()}
    return _qp_json(fake, new)


@route("POST", "/api/qualityprofiles/change_parent")
def qp_change_parent(fake: FakeSonarQube, req: Request) -> None:
    """Changes the parent of a quality profile"""
    qp = _find_qp(fake, require(req, "qualityProfile"), require(req, "language"))
    parent_name = req.params.get("parentQualityProfile")
    if parent_name:
        _find_qp(fake, parent_name, qp["language"])
        if parent_name == qp["name"]:
            raise ApiError(400, "A quality profile cannot inherit from itself")
    qp["parentName"] = parent_name or None


@route("POST", "/api/qualityprofiles/set_default")
def qp_set_default(fake: FakeSonarQube, req: Request) -> None:
    """Sets the default quality profile of a language"""
    qp = _find_qp(fake, require(req, "qualityProfile"), require(req, "language"))
    for other in fake.store.quality_profiles.values():
        if other["language"] == qp["language"]:
            other["isDefault"] = other is qp


@route("GET", "/api/qualityprofiles/projects")
def qp_projects(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Projects associated to a quality profile"""
    key = require(req, "key")
    if key not in fake.store.quality_profiles:
        raise ApiError(404, f"Quality Profile with key '{key}' does not exist")
    result = paginate(req, "results", [{"key": p, "name": p} for p in sorted(fake.store.quality_profiles[key]["projects"])])
    return result | ({"more": False} if fake.version < (10, 0, 0) else {})


@route("GET", "/api/languages/list")
def languages_list(fake: FakeSonarQube, _: Request) -> dict[str, Any]:
    """Languages supported"""
    return {"languages": [{"key": k, "name": v} for k, v in fake.store.languages.items()]}
