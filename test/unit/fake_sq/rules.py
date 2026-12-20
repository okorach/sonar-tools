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
"""Fake rules APIs (search with filters, show, create custom rules from templates, update, delete) and the rules seeded per language"""

from __future__ import annotations

from typing import Any

from .routes import paginate, require
from .server import ApiError, FakeSonarQube, Request, route, seeder

#: language -> repository
_REPOS = {"py": "python", "java": "java", "js": "javascript", "ts": "typescript", "cs": "csharpsquid", "web": "Web", "xml": "xml", "apex": "apex"}
_FEW = ("php", "ruby", "go", "scala", "vbnet", "c", "cpp", "objc", "swift", "abap", "plsql", "rpg", "cobol", "vb", "pli")
_NAMED = (
    ("python:S1142", "py", "CODE_SMELL", "MAJOR", "Functions should not contain too many return statements"),
    ("python:S139", "py", "CODE_SMELL", "MINOR", "Comments should not be located at the end of lines of code"),
    ("python:S5655", "py", "BUG", "CRITICAL", "Function arguments should be passed only once"),
    ("python:S2077", "py", "VULNERABILITY", "BLOCKER", "Formatting SQL queries is security-sensitive"),
    ("python:FunctionComplexity", "py", "CODE_SMELL", "MAJOR", "Functions should not be too complex"),
    ("python:S4790", "py", "SECURITY_HOTSPOT", "CRITICAL", "Using weak hashing algorithms is security-sensitive"),
    ("java:S127", "java", "CODE_SMELL", "MAJOR", "A loop's counter should not be assigned within the loop body"),
    ("java:S1135", "java", "CODE_SMELL", "INFO", "Track uses of TODO tags"),
    ("java:S2259", "java", "BUG", "MAJOR", "Null pointers should not be dereferenced"),
    ("javascript:S1481", "js", "CODE_SMELL", "MINOR", "Unused local variables should be removed"),
    ("csharpsquid:S1135", "cs", "CODE_SMELL", "INFO", "Track uses of TODO tags"),
)
_QUALITY = {"CODE_SMELL": "MAINTAINABILITY", "BUG": "RELIABILITY", "VULNERABILITY": "SECURITY", "SECURITY_HOTSPOT": "SECURITY"}
_IMPACT = {"BLOCKER": "BLOCKER", "CRITICAL": "HIGH", "MAJOR": "MEDIUM", "MINOR": "LOW", "INFO": "INFO"}
_BULK = {"py": 300, "java": 120, "js": 80, "ts": 60, "cs": 60, "web": 20, "xml": 10, "apex": 10}


def _rule(key: str, lang: str, rtype: str, severity: str, name: str, **extra: Any) -> dict[str, Any]:
    repo = key.split(":")[0]
    data = {
        "key": key,
        "repo": repo,
        "name": name,
        "createdAt": "2020-01-01T00:00:00+0000",
        "severity": severity,
        "status": "READY",
        "isTemplate": False,
        "tags": [],
        "sysTags": ["convention"],
        "lang": lang,
        "langName": lang,
        "params": [],
        "type": rtype,
        "impacts": [{"softwareQuality": _QUALITY[rtype], "severity": _IMPACT[severity]}],
        "cleanCodeAttribute": "CLEAR",
        "cleanCodeAttributeCategory": "INTENTIONAL",
        "descriptionSections": [{"key": "default", "content": f"<p>{name}</p>"}],
    }
    return data | extra


@seeder
def seed_rules(fake: FakeSonarQube) -> None:
    """Rules of the main languages, and templates"""
    rules = fake.store.rules
    for key, lang, rtype, sev, name in _NAMED:
        rules[key] = _rule(key, lang, rtype, sev, name)
    for lang, count in _BULK.items():
        repo = _REPOS[lang]
        for i in range(1, count + 1):
            key = f"{repo}:S{10000 + i}"
            rtype = ("CODE_SMELL", "BUG", "VULNERABILITY")[i % 3]
            rules.setdefault(key, _rule(key, lang, rtype, ("MAJOR", "MINOR", "CRITICAL", "BLOCKER", "INFO")[i % 5], f"Rule {key}"))
    for lang in _FEW:
        for i in range(1, 4):
            key = f"{lang}:S{20000 + i}"
            rules[key] = _rule(key, lang, "CODE_SMELL", "MAJOR", f"Rule {key}")
    for key, lang in (("java:S124", "java"), ("java:S2253", "java"), ("python:CustomTemplate", "py")):
        rules[key] = _rule(key, lang, "CODE_SMELL", "MAJOR", "Template rule", isTemplate=True)
    rules["java:S127"]["tags"] = ["my-tag"]
    rules["java:S127"]["mdNote"] = "Extended description"
    rules["java:S1135"]["tags"] = ["todo"]
    rules["java:MyCustomRule"] = _rule(
        "java:MyCustomRule", "java", "CODE_SMELL", "MINOR", "My custom rule", templateKey="java:S2253", mdDesc="Custom"
    )
    rules["java:MyCustomRule"]["params"] = [{"key": "regularExpression", "defaultValue": ".*"}]
    rules["creedengo-python:GCI1"] = _rule("creedengo-python:GCI1", "py", "CODE_SMELL", "MINOR", "Avoid wasting energy")
    # Activate every rule of a language in the built-in profile of that language
    for qp in fake.store.quality_profiles.values():
        if qp["isBuiltIn"]:
            qp["rules"] = {k: {"severity": r["severity"]} for k, r in rules.items() if r["lang"] == qp["language"] and not r["isTemplate"]}


def _csv(value: Any) -> list[str]:
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple)) else [x for x in str(value).split(",") if x]


def _matches(fake: FakeSonarQube, rule: dict[str, Any], params: dict[str, Any]) -> bool:
    if (langs := _csv(params.get("languages"))) and rule["lang"] not in langs:
        return False
    if (repos := _csv(params.get("repositories"))) and rule["repo"] not in repos:
        return False
    if (types := _csv(params.get("types"))) and rule["type"] not in types:
        return False
    if (sevs := _csv(params.get("severities"))) and rule["severity"] not in sevs:
        return False
    if (tags := _csv(params.get("tags"))) and not set(tags) & set(rule["tags"] + rule["sysTags"]):
        return False
    if (q := params.get("q")) and q.lower() not in rule["key"].lower() and q.lower() not in rule["name"].lower():
        return False
    if (tmpl := params.get("is_template")) is not None and (str(tmpl).lower() == "true") != rule["isTemplate"]:
        return False
    if (tk := params.get("template_key")) and rule.get("templateKey") != tk:
        return False
    if (qpk := params.get("qprofile")) and params.get("activation") != "false":
        qp = fake.store.quality_profiles.get(qpk)
        if qp is None or rule["key"] not in qp["rules"]:
            return False
    return True


def _actives(fake: FakeSonarQube, key: str) -> list[dict[str, Any]]:
    return [
        {"qProfile": qp["key"], "inherit": "NONE", "severity": fake.store.rules[key]["severity"], "params": []}
        for qp in fake.store.quality_profiles.values()
        if key in qp["rules"]
    ]


@route("GET", "/api/rules/search")
def rules_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Searches rules"""
    rules = [r for r in fake.store.rules.values() if _matches(fake, r, req.params)]
    result = paginate(req, "rules", rules)
    result["total"] = len(rules)
    result["p"], result["ps"] = result["paging"]["pageIndex"], result["paging"]["pageSize"]
    if req.params.get("qprofile") or req.params.get("activation") == "true":
        result["actives"] = {r["key"]: _actives(fake, r["key"]) for r in result["rules"]}
    if facets := _csv(req.params.get("facets")):
        result["facets"] = []
        for facet in facets:
            field_name = {"languages": "lang", "repositories": "repo", "severities": "severity", "types": "type", "tags": "tags"}.get(facet)
            counts: dict[str, int] = {}
            for rule in rules:
                for val in rule[field_name] if isinstance(rule.get(field_name), list) else [rule.get(field_name)]:
                    counts[val] = counts.get(val, 0) + 1
            result["facets"].append({"property": facet, "values": [{"val": k, "count": v} for k, v in counts.items()]})
    return result


@route("GET", "/api/rules/show")
def rules_show(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Shows a rule"""
    key = require(req, "key")
    if key not in fake.store.rules:
        raise ApiError(404, f"Rule not found: {key}")
    result: dict[str, Any] = {"rule": fake.store.rules[key]}
    if req.params.get("actives") == "true":
        result["actives"] = _actives(fake, key)
    return result


@route("POST", "/api/rules/create")
def rules_create(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Creates a custom rule from a template"""
    template = fake.store.rules.get(require(req, "templateKey"))
    if template is None or not template["isTemplate"]:
        raise ApiError(400, f"The template key doesn't exist: {req.params.get('templateKey')}")
    key = f"{template['repo']}:{require(req, 'customKey')}"
    if key in fake.store.rules:
        raise ApiError(409, f"A rule with the key '{key}' already exists")
    sev = req.params.get("severity", "MAJOR")
    rule = _rule(key, template["lang"], req.params.get("type", "CODE_SMELL"), sev, require(req, "name"), templateKey=template["key"])
    rule["mdDesc"] = req.params.get("markdownDescription", "")
    if impacts := req.params.get("impacts"):
        rule["impacts"] = [{"softwareQuality": i.split("=")[0], "severity": i.split("=")[1]} for i in impacts.split(";")]
    fake.store.rules[key] = rule
    return {"rule": rule}


@route("POST", "/api/rules/update")
def rules_update(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Updates tags, note and fields of a rule"""
    key = require(req, "key")
    if key not in fake.store.rules:
        raise ApiError(404, f"Rule not found: {key}")
    rule = fake.store.rules[key]
    if "tags" in req.params:
        rule["tags"] = _csv(req.params["tags"])
    if "markdown_note" in req.params:
        rule["mdNote"] = req.params["markdown_note"]
    for src, dst in (("name", "name"), ("markdownDescription", "mdDesc"), ("severity", "severity")):
        if src in req.params and rule.get("templateKey"):
            rule[dst] = req.params[src]
    return {"rule": rule}


@route("POST", "/api/rules/delete")
def rules_delete(fake: FakeSonarQube, req: Request) -> None:
    """Deletes a custom rule"""
    key = require(req, "key")
    if key not in fake.store.rules:
        raise ApiError(404, f"Rule not found: {key}")
    del fake.store.rules[key]


@route("GET", "/api/rules/repositories")
def rules_repositories(fake: FakeSonarQube, _: Request) -> dict[str, Any]:
    """Rule repositories"""
    repos = {(r["repo"], r["lang"]) for r in fake.store.rules.values()}
    return {"repositories": [{"key": repo, "name": repo, "language": lang} for repo, lang in sorted(repos)]}


def _qp_by_key(fake: FakeSonarQube, key: str) -> dict[str, Any]:
    if key not in fake.store.quality_profiles:
        raise ApiError(404, f"Quality Profile with key '{key}' does not exist")
    return fake.store.quality_profiles[key]


@route("POST", "/api/qualityprofiles/activate_rule")
def qp_activate_rule(fake: FakeSonarQube, req: Request) -> None:
    """Activates a rule in a quality profile"""
    qp, rule = _qp_by_key(fake, require(req, "key")), require(req, "rule")
    if rule not in fake.store.rules:
        raise ApiError(404, f"Rule '{rule}' not found")
    if qp["isBuiltIn"]:
        raise ApiError(400, "Operation forbidden for built-in Quality Profiles")
    qp["rules"][rule] = {"severity": req.params.get("severity", fake.store.rules[rule]["severity"])}


@route("POST", "/api/qualityprofiles/deactivate_rule")
def qp_deactivate_rule(fake: FakeSonarQube, req: Request) -> None:
    """Deactivates a rule in a quality profile"""
    qp = _qp_by_key(fake, require(req, "key"))
    if qp["isBuiltIn"]:
        raise ApiError(400, "Operation forbidden for built-in Quality Profiles")
    qp["rules"].pop(require(req, "rule"), None)


@route("GET", "/api/qualityprofiles/compare")
def qp_compare(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Compares the rules of 2 quality profiles"""
    left, right = (fake.store.quality_profiles.get(require(req, k)) for k in ("leftKey", "rightKey"))
    if left is None or right is None:
        raise ApiError(404, "Quality profile not found")

    def _rules(keys: set[str]) -> list[dict[str, Any]]:
        return [
            {"key": k, "name": fake.store.rules[k]["name"], "severity": fake.store.rules[k]["severity"]}
            for k in sorted(keys)
            if k in fake.store.rules
        ]

    lkeys, rkeys = set(left["rules"]), set(right["rules"])
    return {
        "left": {"name": left["name"]},
        "right": {"name": right["name"]},
        "inLeft": _rules(lkeys - rkeys),
        "inRight": _rules(rkeys - lkeys),
        "same": _rules(lkeys & rkeys),
        "modified": [],
    }


@route("GET", "/api/qualityprofiles/search_users")
def qp_search_users(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Users allowed to edit a quality profile (none)"""
    return paginate(req, "users", [])


@route("GET", "/api/qualityprofiles/search_groups")
def qp_search_groups(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Groups allowed to edit a quality profile (none)"""
    return paginate(req, "groups", [])


@route("GET", "/api/system/logs")
def system_logs(fake: FakeSonarQube, req: Request) -> str:
    """Server logs"""
    name = req.params.get("name", "app")
    return f"2026.01.01 00:00:00 INFO  web[][o.s.s.a.TomcatAccessLog] fake {name} log\n2026.01.01 00:00:01 WARN  web[][o.s.s.a.Fake] a warning in the {name} log\n"
