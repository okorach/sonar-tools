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
"""Fake issues and security hotspots APIs (search with filters and facets, changelog, comments, transitions), and their initial data"""

from __future__ import annotations

import itertools
import uuid
from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from .aggregations import projects_of
from .routes import require
from .server import ApiError, FakeSonarQube, Request, route, seeder

MAX_RESULTS = 10000
_BASE_DATE = datetime(2025, 1, 1, tzinfo=timezone.utc)
ISSUE_FP = "64e848c0-d5f4-402e-8c80-af6536041b5e"
ISSUE_ACCEPTED = "b6637cb9-3be1-4160-9d08-84622a818ff6"
#: severity, type, quality, rule, language, clean code attribute
_PATTERNS = (
    ("MAJOR", "CODE_SMELL", "MAINTAINABILITY", "python:S1142", "py", "CLEAR", "MEDIUM"),
    ("MINOR", "CODE_SMELL", "MAINTAINABILITY", "python:S139", "py", "CONVENTIONAL", "LOW"),
    ("CRITICAL", "BUG", "RELIABILITY", "python:S5655", "py", "LOGICAL", "HIGH"),
    ("BLOCKER", "VULNERABILITY", "SECURITY", "python:S2077", "py", "TRUSTWORTHY", "BLOCKER"),
    ("INFO", "CODE_SMELL", "MAINTAINABILITY", "java:S1135", "java", "COMPLETE", "INFO"),
    ("MAJOR", "BUG", "RELIABILITY", "java:S2259", "java", "LOGICAL", "MEDIUM"),
    ("MINOR", "CODE_SMELL", "MAINTAINABILITY", "javascript:S1481", "js", "CLEAR", "LOW"),
)
_STATUSES = (
    ("OPEN", None),
    ("OPEN", None),
    ("OPEN", None),
    ("CONFIRMED", None),
    ("RESOLVED", "FALSE-POSITIVE"),
    ("RESOLVED", "WONTFIX"),
    ("CLOSED", "FIXED"),
)
_CATEGORY = {"CLEAR": "INTENTIONAL", "CONVENTIONAL": "CONSISTENT", "LOGICAL": "ADAPTABLE", "TRUSTWORTHY": "RESPONSIBLE", "COMPLETE": "ADAPTABLE"}
_ISSUE_STATUS = {
    ("OPEN", None): "OPEN",
    ("CONFIRMED", None): "CONFIRMED",
    ("RESOLVED", "FALSE-POSITIVE"): "FALSE_POSITIVE",
    ("RESOLVED", "WONTFIX"): "ACCEPTED",
    ("CLOSED", "FIXED"): "FIXED",
}
_SEVERITY_IMPACT = {"BLOCKER": "BLOCKER", "CRITICAL": "HIGH", "MAJOR": "MEDIUM", "MINOR": "LOW", "INFO": "INFO"}


def _file_path(i: int, lang: str) -> str:
    ext = {"py": "py", "java": "java", "js": "js"}[lang]
    return f"src/{lang}/mod{i % 4}/file{i % 9}.{ext}"


def _date(offset_days: int) -> str:
    return (_BASE_DATE + timedelta(days=offset_days)).strftime("%Y-%m-%dT%H:%M:%S%z")


def add_issues(fake: FakeSonarQube, project: str, count: int, key_prefix: str = "") -> None:
    """Adds count deterministic issues to a project"""
    issues = fake.store.issues
    for i in range(count):
        sev, typ, quality, rule, lang, attribute, impact = _PATTERNS[i % len(_PATTERNS)]
        status, resolution = _STATUSES[(i // 3) % len(_STATUSES)]
        path = _file_path(i, lang)
        key = f"{key_prefix}{uuid.UUID(int=(hash((project, i)) & ((1 << 128) - 1)))}" if not key_prefix else f"{key_prefix}{i:05d}"
        issue = {
            "key": key,
            "rule": rule,
            "severity": sev,
            "component": f"{project}:{path}",
            "project": project,
            "path": path,
            "language": lang,
            "line": 10 + i % 200,
            "hash": uuid.uuid4().hex[:32],
            "textRange": {"startLine": 10 + i % 200, "endLine": 10 + i % 200, "startOffset": 0, "endOffset": 20},
            "flows": [],
            "status": status,
            "resolution": resolution,
            "message": f"Fake issue {i} for rule {rule}",
            "effort": f"{5 * (i % 6 + 1)}min",
            "debt": f"{5 * (i % 6 + 1)}min",
            "author": "dev@example.com",
            "tags": ["fake-tag"] if i % 5 == 0 else [],
            "creationDate": _date(i % 700),
            "updateDate": _date(i % 700 + 1),
            "type": typ,
            "scope": "MAIN",
            "quickFixAvailable": False,
            "cleanCodeAttribute": attribute,
            "cleanCodeAttributeCategory": _CATEGORY[attribute],
            "impacts": [{"softwareQuality": quality, "severity": _SEVERITY_IMPACT[sev] if quality != "SECURITY" else "HIGH"}],
            "issueStatus": _ISSUE_STATUS[(status, resolution)],
            "comments": [],
            "changelog": [],
            "assignee": None,
            "branch": None,
        }
        issues[key] = issue


@seeder
def seed_findings(fake: FakeSonarQube) -> None:
    """Issues and hotspots for a few projects. Two issues have fixed keys the tests look for"""
    fake.store.issues = {}
    fake.store.hotspots = {}
    for project, count in (("okorach-oss_sonar-tools", 160), ("test:project1", 60), ("test:project2", 25), ("test:project3", 10), ("TEST", 5)):
        add_issues(fake, project, count)
    keys = [k for k, i in fake.store.issues.items() if i["project"] == "test:project1"]
    for key, new_key, status, resolution in ((keys[0], ISSUE_FP, "RESOLVED", "FALSE-POSITIVE"), (keys[1], ISSUE_ACCEPTED, "RESOLVED", "WONTFIX")):
        issue = fake.store.issues.pop(key)
        issue |= {
            "key": new_key,
            "status": status,
            "resolution": resolution,
            "type": "CODE_SMELL",
            "issueStatus": _ISSUE_STATUS[(status, resolution)],
        }
        fake.store.issues[new_key] = issue
    fp = fake.store.issues[ISSUE_FP]
    for n in range(15):  # a long history, the last change being the resolution as false positive
        fp["changelog"].append(
            {
                "user": "admin",
                "userName": "Administrator",
                "creationDate": _date(300 + n),
                "diffs": [{"key": "severity" if n % 2 else "assignee", "oldValue": "A", "newValue": "B"}],
            }
        )
    fp["changelog"][-1]["diffs"] = [
        {"key": "resolution", "newValue": "FALSE-POSITIVE"},
        {"key": "status", "oldValue": "OPEN", "newValue": "RESOLVED"},
    ]
    for i in range(40):
        sev, _, _, rule, _, _, _ = _PATTERNS[i % 3]
        hid = f"hs-{i:05d}"
        status = "TO_REVIEW" if i % 3 else "REVIEWED"
        fake.store.hotspots[hid] = {
            "key": hid,
            "component": f"okorach-oss_sonar-tools:src/py/mod{i % 4}/file{i % 9}.py",
            "project": "okorach-oss_sonar-tools",
            "securityCategory": "weak-cryptography" if i % 2 else "sql-injection",
            "vulnerabilityProbability": ("HIGH", "MEDIUM", "LOW")[i % 3],
            "status": status,
            "resolution": "SAFE" if status == "REVIEWED" else None,
            "line": 20 + i,
            "message": f"Fake hotspot {i}",
            "author": "dev@example.com",
            "creationDate": _date(i),
            "updateDate": _date(i + 1),
            "ruleKey": "python:S4790",
            "comments": [],
            "assignee": None,
        }


# ----- Issues search -----


def _csv(req: Request, name: str) -> list[str]:
    return [v for v in req.params.get(name, "").split(",") if v]


def _parse_date(value: str) -> datetime:
    value = value.replace("+0000", "+00:00")
    d = datetime.fromisoformat(value) if "T" in value else datetime.fromisoformat(value + "T00:00:00+00:00")
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _filters(fake: FakeSonarQube, req: Request) -> dict[str, Callable[[dict[str, Any]], bool]]:
    """One predicate per filter parameter present in the request, indexed by facet name when the filter has a facet"""
    p = req.params
    f: dict[str, Callable[[dict[str, Any]], bool]] = {}
    comps = _csv(req, "components") + _csv(req, "componentKeys") + _csv(req, "projects")
    if comps:
        members = {c: projects_of(fake, c, p.get("branch")) or set() for c in comps}
        f["components"] = lambda i: any(
            i["project"] == c or i["project"] in members[c] or i["component"] == c or i["component"].startswith(c + "/") for c in comps
        )
    for param, field_name, facet in (
        ("severities", "severity", "severities"),
        ("types", "type", "types"),
        ("statuses", "status", "statuses"),
        ("issueStatuses", "issueStatus", "issueStatuses"),
        ("resolutions", "resolution", "resolutions"),
        ("rules", "rule", "rules"),
        ("languages", "language", "languages"),
        ("scopes", "scope", "scopes"),
        ("author", "author", "authors"),
        ("cleanCodeAttributeCategories", "cleanCodeAttributeCategory", "cleanCodeAttributeCategories"),
    ):
        values = _csv(req, param)
        if values:
            f[facet] = lambda i, v=values, fld=field_name: str(i.get(fld)) in v
    if "issues" in p:
        f["issues"] = lambda i, v=_csv(req, "issues"): i["key"] in v
    if "tags" in p:
        f["tags"] = lambda i, v=_csv(req, "tags"): bool(set(i["tags"]) & set(v))
    if "impactSeverities" in p:
        f["impactSeverities"] = lambda i, v=_csv(req, "impactSeverities"): any(x["severity"] in v for x in i["impacts"])
    if "impactSoftwareQualities" in p:
        f["impactSoftwareQualities"] = lambda i, v=_csv(req, "impactSoftwareQualities"): any(x["softwareQuality"] in v for x in i["impacts"])
    if "directories" in p:
        f["directories"] = lambda i, v=_csv(req, "directories"): i["path"].rsplit("/", 1)[0] in v
    if "files" in p:
        f["files"] = lambda i, v=_csv(req, "files"): i["path"] in v
    if "assignees" in p:
        f["assignees"] = lambda i, v=_csv(req, "assignees"): (i["assignee"] or "") in v
    if "createdAfter" in p:
        f["createdAfter"] = lambda i, d=_parse_date(p["createdAfter"]): _parse_date(i["creationDate"]) >= d
    if "createdBefore" in p:
        f["createdBefore"] = lambda i, d=_parse_date(p["createdBefore"]) + timedelta(days=1 if "T" not in p["createdBefore"] else 0): (
            _parse_date(i["creationDate"]) <= d
        )
    if "createdAt" in p:
        f["createdAt"] = lambda i, d=_parse_date(p["createdAt"]): _parse_date(i["creationDate"]) == d
    if "branch" in p:
        f["branch"] = lambda i, b=p["branch"]: b in ("master", "main") or i["branch"] == b
    if "pullRequest" in p:
        f["pullRequest"] = lambda _: False
    return f


def _facet_values(issues: list[dict[str, Any]], facet: str) -> list[dict[str, Any]]:
    getters: dict[str, Callable[[dict[str, Any]], list[Any]]] = {
        "severities": lambda i: [i["severity"]],
        "types": lambda i: [i["type"]],
        "statuses": lambda i: [i["status"]],
        "issueStatuses": lambda i: [i["issueStatus"]],
        "resolutions": lambda i: [i["resolution"]] if i["resolution"] else [],
        "rules": lambda i: [i["rule"]],
        "languages": lambda i: [i["language"]],
        "tags": lambda i: i["tags"],
        "directories": lambda i: [i["path"].rsplit("/", 1)[0]],
        "files": lambda i: [i["path"]],
        "fileUuids": lambda i: [str(uuid.uuid5(uuid.NAMESPACE_URL, i["component"]))],
        "scopes": lambda i: [i["scope"]],
        "projects": lambda i: [i["project"]],
        "authors": lambda i: [i["author"]],
        "assignees": lambda i: [i["assignee"]] if i["assignee"] else [],
        "impactSeverities": lambda i: [x["severity"] for x in i["impacts"]],
        "impactSoftwareQualities": lambda i: [x["softwareQuality"] for x in i["impacts"]],
        "cleanCodeAttributeCategories": lambda i: [i["cleanCodeAttributeCategory"]],
        "createdAt": lambda i: [i["creationDate"][:7] + "-01"],
    }
    counter = Counter(v for i in issues for v in getters.get(facet, lambda _: [])(i))
    return [{"val": v, "count": c} for v, c in sorted(counter.items(), key=lambda kv: (-kv[1], str(kv[0])))]


def _issue_json(issue: dict[str, Any], with_comments: bool) -> dict[str, Any]:
    data = {k: v for k, v in issue.items() if k not in ("changelog", "path", "language", "branch", "assignee", "comments")}
    if with_comments:
        data["comments"] = issue["comments"]
    if issue["assignee"]:
        data["assignee"] = issue["assignee"]
    if issue["resolution"] is None:
        data.pop("resolution")
    return data


@route("GET", "/api/issues/search")
def issues_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Searches issues with filters, facets and paging"""
    filters = _filters(fake, req)
    all_issues = list(fake.store.issues.values())
    found = [i for i in all_issues if all(f(i) for f in filters.values())]
    page, size = int(req.params.get("p", 1)), min(int(req.params.get("ps", 100)), 500)
    if page * size > MAX_RESULTS:
        raise ApiError(400, f"Can return only the first {MAX_RESULTS} results. {page * size}th result asked.")
    sort = req.params.get("s", "FILE_LINE")
    keyfunc = {"CREATION_DATE": lambda i: i["creationDate"], "UPDATE_DATE": lambda i: i["updateDate"], "SEVERITY": lambda i: i["severity"]}.get(
        sort, lambda i: (i["component"], i["line"])
    )
    found.sort(key=keyfunc, reverse=req.params.get("asc", "true") == "false")
    page_issues = list(itertools.islice(found, (page - 1) * size, page * size))
    with_comments = "comments" in req.params.get("additionalFields", "")
    files = {i["component"]: i for i in page_issues}
    out: dict[str, Any] = {
        "total": len(found),
        "p": page,
        "ps": size,
        "paging": {"pageIndex": page, "pageSize": size, "total": len(found)},
        "effortTotal": 5 * len(found),
        "issues": [_issue_json(i, with_comments) for i in page_issues],
        "components": [
            {
                "key": c,
                "uuid": str(uuid.uuid5(uuid.NAMESPACE_URL, c)),
                "path": i["path"],
                "name": i["path"].rsplit("/", 1)[-1],
                "qualifier": "FIL",
                "enabled": True,
            }
            for c, i in files.items()
        ],
    }
    wanted = _csv(req, "facets")
    if wanted:
        facets = []
        for facet in wanted:
            others = [f for name, f in filters.items() if name != facet]
            subset = [i for i in all_issues if all(f(i) for f in others)]
            facets.append({"property": facet, "values": _facet_values(subset, facet)[:100]})
        out["facets"] = facets
    return out


def _issue(fake: FakeSonarQube, key: str) -> dict[str, Any]:
    if key not in fake.store.issues:
        raise ApiError(404, f"Issue with key '{key}' does not exist")
    return fake.store.issues[key]


def _log(issue: dict[str, Any], *diffs: dict[str, Any]) -> None:
    issue["changelog"].append(
        {
            "user": "admin",
            "userName": "Administrator",
            "creationDate": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z"),
            "diffs": list(diffs),
        }
    )
    issue["updateDate"] = issue["changelog"][-1]["creationDate"]


@route("GET", "/api/issues/changelog")
def issues_changelog(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Changelog of an issue"""
    return {"changelog": _issue(fake, require(req, "issue"))["changelog"]}


@route("POST", "/api/issues/add_comment")
def issues_add_comment(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Adds a comment to an issue"""
    issue = _issue(fake, require(req, "issue"))
    comment = {
        "key": uuid.uuid4().hex,
        "login": "admin",
        "htmlText": require(req, "text"),
        "markdown": req.params["text"],
        "updatable": True,
        "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    issue["comments"].append(comment)
    return {"issue": _issue_json(issue, True)}


@route("POST", "/api/issues/delete_comment")
def issues_delete_comment(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Deletes an issue comment"""
    key = require(req, "comment")
    for issue in fake.store.issues.values():
        for c in issue["comments"]:
            if c["key"] == key:
                issue["comments"].remove(c)
                return {"issue": _issue_json(issue, True)}
    raise ApiError(404, f"Comment '{key}' not found")


@route("POST", "/api/issues/set_severity")
def issues_set_severity(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Changes the severity of an issue (legacy) or an impact severity (MQR)"""
    issue = _issue(fake, require(req, "issue"))
    mqr = fake.version >= (10, 2, 0) and fake.store.mqr_mode == "MQR"
    if "impact" in req.params:
        quality, _, sev = req.params["impact"].partition("=")
        if quality not in ("MAINTAINABILITY", "RELIABILITY", "SECURITY"):
            raise ApiError(400, f"Value of parameter 'impact' ({req.params['impact']}) must be one of: [MAINTAINABILITY, RELIABILITY, SECURITY]")
        if sev not in ("INFO", "LOW", "MEDIUM", "HIGH", "BLOCKER"):
            raise ApiError(400, f"Value of parameter 'impact' ({req.params['impact']}) must be one of: [INFO, LOW, MEDIUM, HIGH, BLOCKER]")
        for x in issue["impacts"]:
            if x["softwareQuality"] == quality:
                x["severity"] = sev
        _log(issue, {"key": "impactSeverity", "newValue": sev})
    else:
        sev = require(req, "severity")
        if sev not in ("INFO", "MINOR", "MAJOR", "CRITICAL", "BLOCKER"):
            raise ApiError(400, f"Value of parameter 'severity' ({sev}) must be one of: [INFO, MINOR, MAJOR, CRITICAL, BLOCKER]")
        if mqr:
            raise ApiError(400, "Changing the severity of an issue is not supported in MQR mode, use the impact parameter")
        _log(issue, {"key": "severity", "oldValue": issue["severity"], "newValue": sev})
        issue["severity"] = sev
    return {"issue": _issue_json(issue, False)}


@route("POST", "/api/issues/set_type")
def issues_set_type(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Changes the type of an issue (not in MQR mode)"""
    issue = _issue(fake, require(req, "issue"))
    typ = require(req, "type")
    if typ not in ("CODE_SMELL", "BUG", "VULNERABILITY"):
        raise ApiError(400, f"Value of parameter 'type' ({typ}) must be one of: [CODE_SMELL, BUG, VULNERABILITY]")
    if fake.version >= (10, 2, 0) and fake.store.mqr_mode == "MQR":
        raise ApiError(400, "Changing the type of an issue is not supported in MQR mode")
    _log(issue, {"key": "type", "oldValue": issue["type"], "newValue": typ})
    issue["type"] = typ
    return {"issue": _issue_json(issue, False)}


@route("POST", "/api/issues/set_tags")
def issues_set_tags(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Sets the tags of an issue"""
    issue = _issue(fake, require(req, "issue"))
    issue["tags"] = [t for t in req.params.get("tags", "").split(",") if t]
    return {"issue": _issue_json(issue, False)}


@route("POST", "/api/issues/assign")
def issues_assign(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Assigns an issue"""
    issue = _issue(fake, require(req, "issue"))
    assignee = req.params.get("assignee") or None
    if assignee and assignee not in fake.store.users:
        raise ApiError(404, f"User '{assignee}' not found")
    _log(issue, {"key": "assignee", "oldValue": issue["assignee"], "newValue": assignee})
    issue["assignee"] = assignee
    return {"issue": _issue_json(issue, False)}


_TRANSITIONS = {
    "confirm": ("CONFIRMED", None, "CONFIRMED"),
    "unconfirm": ("REOPENED", None, "OPEN"),
    "reopen": ("REOPENED", None, "OPEN"),
    "resolve": ("RESOLVED", "FIXED", "FIXED"),
    "falsepositive": ("RESOLVED", "FALSE-POSITIVE", "FALSE_POSITIVE"),
    "wontfix": ("RESOLVED", "WONTFIX", "ACCEPTED"),
    "accept": ("RESOLVED", "WONTFIX", "ACCEPTED"),
}


@route("POST", "/api/issues/do_transition")
def issues_do_transition(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Applies a workflow transition to an issue"""
    issue = _issue(fake, require(req, "issue"))
    transition = require(req, "transition")
    if transition not in _TRANSITIONS:
        raise ApiError(400, f"Transition '{transition}' is not valid")
    status, resolution, issue_status = _TRANSITIONS[transition]
    _log(issue, {"key": "status", "oldValue": issue["status"], "newValue": status})
    issue |= {"status": status, "resolution": resolution, "issueStatus": issue_status}
    return {"issue": _issue_json(issue, False)}


# ----- Hotspots -----


def _hotspot(fake: FakeSonarQube, key: str) -> dict[str, Any]:
    if key not in fake.store.hotspots:
        raise ApiError(404, f"Hotspot '{key}' does not exist")
    return fake.store.hotspots[key]


def _hotspot_json(h: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in h.items() if k not in ("comments", "assignee") and v is not None} | (
        {"assignee": h["assignee"]} if h["assignee"] else {}
    )


@route("GET", "/api/hotspots/search")
def hotspots_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Searches security hotspots"""
    if "project" in req.params:
        projects_of(fake, req.params["project"], req.params.get("branch"))  # 404 on an unknown application branch
    found = [
        h
        for h in fake.store.hotspots.values()
        if (
            req.params.get("project") in (None, h["project"])
            or h["project"] in (projects_of(fake, req.params["project"], req.params.get("branch")) or ())
        )
        and req.params.get("status") in (None, h["status"])
        and req.params.get("resolution") in (None, h["resolution"])
        and ("hotspots" not in req.params or h["key"] in _csv(req, "hotspots"))
    ]
    page, size = int(req.params.get("p", 1)), min(int(req.params.get("ps", 100)), 500)
    return {
        "paging": {"pageIndex": page, "pageSize": size, "total": len(found)},
        "hotspots": [_hotspot_json(h) for h in list(itertools.islice(found, (page - 1) * size, page * size))],
        "components": [],
    }


@route("GET", "/api/hotspots/show")
def hotspots_show(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Shows a security hotspot"""
    h = _hotspot(fake, require(req, "hotspot"))
    return _hotspot_json(h) | {
        "component": {"key": h["component"], "qualifier": "FIL", "name": h["component"].rsplit("/", 1)[-1], "path": h["component"].partition(":")[2]},
        "project": {"key": h["project"], "name": h["project"]},
        "rule": {
            "key": h["ruleKey"],
            "name": "Fake hotspot rule",
            "securityCategory": h["securityCategory"],
            "vulnerabilityProbability": h["vulnerabilityProbability"],
        },
        "changelog": [],
        "comment": h["comments"],
        "canChangeStatus": True,
    }


@route("POST", "/api/hotspots/change_status")
def hotspots_change_status(fake: FakeSonarQube, req: Request) -> None:
    """Changes the status of a hotspot"""
    h = _hotspot(fake, require(req, "hotspot"))
    status = require(req, "status")
    if status not in ("TO_REVIEW", "REVIEWED"):
        raise ApiError(400, f"Value of parameter 'status' ({status}) must be one of: [TO_REVIEW, REVIEWED]")
    h["status"] = status
    h["resolution"] = req.params.get("resolution") if status == "REVIEWED" else None


@route("POST", "/api/hotspots/add_comment")
def hotspots_add_comment(fake: FakeSonarQube, req: Request) -> None:
    """Comments a hotspot"""
    _hotspot(fake, require(req, "hotspot"))["comments"].append(
        {"key": uuid.uuid4().hex, "login": "admin", "htmlText": require(req, "comment"), "markdown": req.params["comment"], "createdAt": _date(0)}
    )


@route("POST", "/api/hotspots/assign")
def hotspots_assign(fake: FakeSonarQube, req: Request) -> None:
    """Assigns a hotspot"""
    _hotspot(fake, require(req, "hotspot"))["assignee"] = req.params.get("assignee") or None


@route("GET", "/api/projects/export_findings")
def projects_export_findings(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Exports all issues and hotspots of a project in one call"""
    project = require(req, "project")
    out = [_issue_json(i, True) for i in fake.store.issues.values() if i["project"] == project]
    out += [_hotspot_json(h) | {"type": "SECURITY_HOTSPOT"} for h in fake.store.hotspots.values() if h["project"] == project]
    return {"export_findings": out}
