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
"""Fake settings APIs: definitions, global and project values, set and reset"""

from __future__ import annotations

from typing import Any

from .routes import require
from .server import ApiError, FakeSonarQube, Request, route, seeder

#: key, type, default value, multi valued, category
_DEFINITIONS = (
    ("sonar.dbcleaner.daysBeforeDeletingClosedIssues", "INTEGER", "30", False, "housekeeping"),
    ("sonar.dbcleaner.weeksBeforeKeepingOnlyOneSnapshotByWeek", "INTEGER", "4", False, "housekeeping"),
    ("sonar.dbcleaner.daysBeforeDeletingInactiveBranchesAndPRs", "INTEGER", "30", False, "housekeeping"),
    ("sonar.cpd.cross_project", "BOOLEAN", "false", False, "general"),
    ("sonar.cpd.minimumTokens", "INTEGER", "100", False, "general"),
    ("sonar.exclusions", "STRING", "", True, "exclusions"),
    ("sonar.inclusions", "STRING", "", True, "exclusions"),
    ("sonar.global.exclusions", "STRING", "", True, "exclusions"),
    ("sonar.test.exclusions", "STRING", "", True, "exclusions"),
    ("sonar.python.file.suffixes", "STRING", "py", True, "languages"),
    ("sonar.java.file.suffixes", "STRING", ".java,.jav", True, "languages"),
    ("sonar.javascript.file.suffixes", "STRING", ".js,.jsx,.mjs,.cjs,.vue", True, "languages"),
    ("sonar.filesize.limit", "INTEGER", "20", False, "general"),
    ("sonar.forceAuthentication", "BOOLEAN", "true", False, "security"),
    ("sonar.scm.disabled", "BOOLEAN", "false", False, "scm"),
    ("sonar.scm.provider", "STRING", "", False, "scm"),
    ("sonar.core.startTime", "STRING", "2025-01-01T00:00:00+0000", False, "general"),
    ("sonar.auth.github.apiUrl", "STRING", "https://api.github.com", False, "authentication"),
    ("sonar.plugins.risk.consent", "SINGLE_SELECT_LIST", "NOT_ACCEPTED", False, "general"),
    ("sonar.something", "STRING", "", False, "general"),
    ("sonar.login.message", "TEXT", "", False, "general"),
    ("sonar.announcement.message", "TEXT", "", False, "general"),
    ("sonar.qualitygate.timeout", "INTEGER", "300", False, "general"),
    ("sonar.technicalDebt.ratingGrid", "STRING", "0.05,0.1,0.2,0.5", True, "technicalDebt"),
    ("sonar.technicalDebt.developmentCost", "INTEGER", "30", False, "technicalDebt"),
    ("sonar.lf.logoUrl", "STRING", "", False, "general"),
)
_INTERNAL = ("sonar.core.startTime", "sonar.plugins.risk.consent")
_GLOBAL_ONLY = ("sonar.forceAuthentication", "sonar.core.startTime", "sonar.auth.github.apiUrl", "sonar.plugins.risk.consent", "sonar.lf.logoUrl")


def _definitions(fake: FakeSonarQube) -> list[dict[str, Any]]:
    defs = [(*d,) for d in _DEFINITIONS]
    if fake.version >= (10, 8, 0):
        defs.append(("sonar.autodetect.ai.code", "BOOLEAN", "true", False, "ai_code"))
    out = []
    for key, typ, default, multi, category in defs:
        d: dict[str, Any] = {"key": key, "name": key, "type": typ, "category": category, "subCategory": category, "multiValues": multi, "options": []}
        if default != "":
            d["defaultValue"] = default
        if key in _INTERNAL:
            d["category"] = "internal"
        if key == "sonar.plugins.risk.consent":
            d["options"] = ["NOT_ACCEPTED", "ACCEPTED"]
        out.append(d)
    return out


def _definition(fake: FakeSonarQube, key: str) -> dict[str, Any] | None:
    return next((d for d in _definitions(fake) if d["key"] == key), None)


@route("GET", "/api/settings/list_definitions")
def settings_list_definitions(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Setting definitions"""
    comp = req.params.get("component")
    return {"definitions": [d for d in _definitions(fake) if comp is None or d["key"] not in _GLOBAL_ONLY]}


def _values(fake: FakeSonarQube, comp: str | None) -> dict[str, Any]:
    return fake.store.settings if comp is None else fake.store.project_settings.setdefault(comp, {})


def _setting_json(fake: FakeSonarQube, key: str, value: Any, definition: dict[str, Any] | None, comp: str | None, inherited: bool) -> dict[str, Any]:
    data: dict[str, Any] = {"key": key, "inherited": inherited}
    if definition is not None and definition["multiValues"]:
        data["values"] = value if isinstance(value, list) else [v for v in str(value).split(",") if v]
    else:
        data["value"] = value
    if comp is not None and (parent := fake.store.settings.get(key)) is not None:
        data["parentValue"] = parent
    return data


@route("GET", "/api/settings/values")
def settings_values(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Values of settings that are set, or have a default value"""
    keys = [k for k in req.params.get("keys", "").split(",") if k]
    comp = req.params.get("component")
    if comp is not None and comp not in fake.store.projects:
        raise ApiError(404, f"Component key '{comp}' not found")
    own = _values(fake, comp)
    result = []
    candidates = keys or sorted(set(fake.store.settings) | set(own) | {d["key"] for d in _definitions(fake) if "defaultValue" in d})
    for key in candidates:
        definition = _definition(fake, key)
        if key in own:
            result.append(_setting_json(fake, key, own[key], definition, comp, False))
        elif key in fake.store.settings:
            result.append(_setting_json(fake, key, fake.store.settings[key], definition, comp, True))
        elif definition is not None and "defaultValue" in definition:
            result.append(_setting_json(fake, key, definition["defaultValue"], definition, comp, True))
    return {"settings": result}


@route("POST", "/api/settings/set")
def settings_set(fake: FakeSonarQube, req: Request) -> None:
    """Sets a setting value"""
    key = require(req, "key")
    comp = req.params.get("component") or req.params.get("project")
    definition = _definition(fake, key)
    if definition is None and key != "projects.default.visibility":
        raise ApiError(400, f"Setting '{key}' is not defined")
    if comp is not None and comp not in fake.store.projects:
        raise ApiError(404, f"Component key '{comp}' not found")
    if "values" in req.params:
        value: Any = [v for v in req.params["values"].split(",") if v]
    elif "value" in req.params:
        value = req.params["value"]
    elif "fieldValues" in req.params:
        value = req.params["fieldValues"]
    else:
        raise ApiError(400, "Either 'value', 'values' or 'fieldValues' must be provided")
    if definition is not None and definition["type"] == "BOOLEAN" and str(value).lower() not in ("true", "false"):
        raise ApiError(400, f"Value '{value}' must be a boolean")
    if definition is not None and definition["type"] == "INTEGER" and not str(value).lstrip("-").isdigit():
        raise ApiError(400, f"Value '{value}' must be an integer")
    _values(fake, comp)[key] = value


@route("POST", "/api/settings/reset")
def settings_reset(fake: FakeSonarQube, req: Request) -> None:
    """Resets settings to their default value"""
    comp = req.params.get("component")
    for key in [k for k in require(req, "keys").split(",") if k]:
        _values(fake, comp).pop(key, None)
