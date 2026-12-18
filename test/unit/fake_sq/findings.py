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
from urllib.parse import unquote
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


_VALID_STATUSES = ("OPEN", "CONFIRMED", "REOPENED", "RESOLVED", "CLOSED")
_DIRS = ("src", "conf", "tools", "migration", "test/unit", "src/sonar/permissions", "src/sonar/util", "src/sonar/dce", "src/cli")


def _file_path(i: int, lang: str) -> str:
    ext = {"py": "py", "java": "java", "js": "js"}[lang]
    return f"{_DIRS[i % len(_DIRS)]}/file{i % 9}.{ext}"


def _date(offset_days: int) -> str:
    return (_BASE_DATE + timedelta(days=offset_days)).strftime("%Y-%m-%dT%H:%M:%S%z")


def add_issues(
    fake: FakeSonarQube, project: str, count: int, key_prefix: str = "", paths: Callable[[int], str] | None = None, all_open: bool = False
) -> None:
    """Adds count deterministic issues to a project. paths gives the file of each issue, all_open makes all issues OPEN and created on the same day (like the bulk-loaded projects of the tests)"""
    issues = fake.store.issues
    for i in range(count):
        sev, typ, quality, rule, lang, attribute, impact = _PATTERNS[0 if all_open else i % len(_PATTERNS)]
        status, resolution = ("OPEN", None) if all_open else _STATUSES[(i // 3) % len(_STATUSES)]
        path = paths(i) if paths else _file_path(i, lang)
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
            "tags": ["fake-tag"] if path.startswith("test/") else [],
            "creationDate": _date(0 if all_open else i % 700),
            "updateDate": _date(1 if all_open else i % 700 + 1),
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


_BIG = (  # project, file of the issue n: flat projects have 100 or 120 files, the structured one has 2 directories
    ("12k-issues-flat-100-files", lambda i: f"file{i % 100}.py"),
    ("12k-issues-flat-120-files", lambda i: f"file{i % 120}.py"),
    ("12k-issues-2-dirs", lambda i: f"src{1 + i % 2}/file{i % 50}.py"),
)


def _seed_12k(fake: FakeSonarQube) -> None:
    """Three projects with 12000 issues, to exercise the searches that need splitting (a search returns 10000 issues max)"""
    for project, paths in _BIG:
        add_issues(fake, project, 12000, key_prefix=f"{project}-", paths=paths, all_open=True)


def _seed_history(issue: dict[str, Any], count: int, last_date: datetime) -> None:
    """A long changelog with every kind of change, the last one being the resolution as false positive on last_date"""
    steps: list[list[dict[str, Any]]] = [
        [{"key": "assignee", "newValue": "admin"}],
        [{"key": "severity", "oldValue": "MAJOR", "newValue": "MINOR"}],
        [{"key": "status", "oldValue": "OPEN", "newValue": "CONFIRMED"}],
        [{"key": "status", "oldValue": "CONFIRMED", "newValue": "REOPENED"}],
        [{"key": "resolution", "newValue": "WONTFIX"}, {"key": "status", "oldValue": "REOPENED", "newValue": "RESOLVED"}],
        [{"key": "assignee", "oldValue": "admin"}],
        [{"key": "status", "oldValue": "RESOLVED", "newValue": "REOPENED"}],
    ]
    for n in range(count - 1):
        step = steps[n % len(steps)] if n < len(steps) else [{"key": "severity", "oldValue": "MINOR", "newValue": "MAJOR"}]
        date = last_date - timedelta(days=count - 1 - n)
        issue["changelog"].append({"user": "admin", "userName": "Administrator", "creationDate": date.strftime("%Y-%m-%dT%H:%M:%S%z"), "diffs": step})
    issue["changelog"].append(
        {
            "user": "admin",
            "userName": "Administrator",
            "creationDate": (last_date + timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%S%z"),
            "diffs": [{"key": "resolution", "newValue": "FALSE-POSITIVE"}, {"key": "status", "oldValue": "OPEN", "newValue": "RESOLVED"}],
        }
    )


@seeder
def seed_findings(fake: FakeSonarQube) -> None:
    """Issues and hotspots for a few projects. Two issues have fixed keys the tests look for"""
    fake.store.issues = {}
    fake.store.hotspots = {}
    _seed_12k(fake)
    if fake.edition != "community":
        for pr in ("5", "7"):
            add_issues(fake, "okorach-oss_sonar-tools", 12, key_prefix=f"pr{pr}-")
            for issue in [i for k, i in fake.store.issues.items() if k.startswith(f"pr{pr}-")]:
                issue["pullRequest"] = pr
    for project, count in (
        ("okorach-oss_sonar-tools", 160),
        ("test:project1", 60),
        ("test:project2", 25),
        ("test:project3", 10),
        ("TEST", 5),
        ("TESTSYNC", 160),
    ):
        add_issues(fake, project, count)
    try:  # the keys and history size the tests expect depend on the platform
        from credentials import _PLATFORMS as live  # pylint: disable=import-outside-toplevel

        cfg = live.get(fake.profile.name, live["latest"])
    except ImportError:
        cfg = {"ISSUE_FP": ISSUE_FP, "ISSUE_ACCEPTED": ISSUE_ACCEPTED, "ISSUE_FP_NBR_CHANGELOGS": 15, "ISSUE_FP_CHANGELOG_DATE": _BASE_DATE}
    fp_key, accepted_key = cfg["ISSUE_FP"], cfg["ISSUE_ACCEPTED"]
    keys = [k for k, i in fake.store.issues.items() if i["project"] == "test:project1"]
    for key, new_key, status, resolution in ((keys[0], fp_key, "RESOLVED", "FALSE-POSITIVE"), (keys[1], accepted_key, "RESOLVED", "WONTFIX")):
        issue = fake.store.issues.pop(key)
        issue |= {
            "key": new_key,
            "status": status,
            "resolution": resolution,
            "type": "CODE_SMELL",
            "issueStatus": _ISSUE_STATUS[(status, resolution)],
        }
        fake.store.issues[new_key] = issue
    _seed_history(fake.store.issues[fp_key], cfg["ISSUE_FP_NBR_CHANGELOGS"], cfg["ISSUE_FP_CHANGELOG_DATE"] or _BASE_DATE)
    for project, count, prefix in (("okorach-oss_sonar-tools", 40, "hs"), ("test:juice-shop", 12, "js")):
        for i in range(count):
            hid = f"{prefix}-{i:05d}"
            status = "TO_REVIEW" if i % 3 else "REVIEWED"
            fake.store.hotspots[hid] = {
                "key": hid,
                "component": f"{project}:src/py/mod{i % 4}/file{i % 9}.py",
                "project": project,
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
                "branch": "develop" if i % 4 == 0 and project == "okorach-oss_sonar-tools" and fake.edition != "community" else None,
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
        if param == "statuses" and (bad := [v for v in values if v not in _VALID_STATUSES]):
            raise ApiError(400, f"Value of parameter 'statuses' ({bad[0]}) must be one of: [{', '.join(_VALID_STATUSES)}]")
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
        # Since 10.2 searching a directory also searches its sub directories, "/" being the root
        nested = fake.version >= (10, 2, 0)
        f["directories"] = lambda i, v=_csv(req, "directories"): any(_in_dir(i["path"], d, nested) for d in v)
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
    f["branch"] = lambda i: _in_scope(i, p)
    if "resolved" in p:
        f["resolved"] = lambda i, r=p["resolved"] == "true": (i["resolution"] is not None) == r
    return f


def _in_scope(finding: dict[str, Any], params: dict[str, str]) -> bool:
    """Whether a finding is on the branch or pull request searched. Without any, only the main branch is searched"""
    if "pullRequest" in params:
        return finding.get("pullRequest") == params["pullRequest"]
    if finding.get("pullRequest"):
        return False
    if "branch" in params:
        return finding["branch"] == params["branch"] or (finding["branch"] is None and params["branch"] in ("master", "main"))
    return finding["branch"] is None


def _dir(path: str) -> str:
    return path.rsplit("/", 1)[0] if "/" in path else "/"


def _in_dir(path: str, directory: str, nested: bool) -> bool:
    directory = unquote(directory)
    if nested:
        return directory == "/" or _dir(path) == directory or path.startswith(directory.rstrip("/") + "/")
    return _dir(path) == directory


def _facet_values(issues: list[dict[str, Any]], facet: str) -> list[dict[str, Any]]:
    getters: dict[str, Callable[[dict[str, Any]], list[Any]]] = {
        "severities": lambda i: [i["severity"]],
        "types": lambda i: [i["type"]],
        "statuses": lambda i: [i["status"]],
        "issueStatuses": lambda i: [i["issueStatus"]],
        "resolutions": lambda i: [i["resolution"] or ""],
        "rules": lambda i: [i["rule"]],
        "languages": lambda i: [i["language"]],
        "tags": lambda i: i["tags"],
        "directories": lambda i: [_dir(i["path"])],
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
    with_comments = any(x in req.params.get("additionalFields", "") for x in ("comments", "_all"))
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
        _log(issue, {"key": "impactSeverity", "newValue": f"{quality}:{sev}"})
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


_FROM = {
    "confirm": ("OPEN", "REOPENED"),
    "unconfirm": ("CONFIRMED",),
    "reopen": ("RESOLVED",),
    "resolve": ("OPEN", "REOPENED", "CONFIRMED"),
    "falsepositive": ("OPEN", "REOPENED", "CONFIRMED"),
    "wontfix": ("OPEN", "REOPENED", "CONFIRMED"),
    "accept": ("OPEN", "REOPENED", "CONFIRMED"),
}


@route("POST", "/api/issues/do_transition")
def issues_do_transition(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Applies a workflow transition to an issue"""
    issue = _issue(fake, require(req, "issue"))
    transition = require(req, "transition")
    if transition not in _TRANSITIONS:
        raise ApiError(400, f"Transition '{transition}' is not valid")
    if (transition == "accept" and fake.version < (10, 2, 0)) or (transition == "wontfix" and fake.version >= (10, 2, 0)):
        raise ApiError(400, f"Transition '{transition}' is not valid")
    if issue["status"] not in _FROM[transition]:
        raise ApiError(400, f"Transition from state {issue['status']} does not exist")
    status, resolution, issue_status = _TRANSITIONS[transition]
    diffs = [{"key": "resolution", "newValue": resolution}] if resolution else []
    diffs.append({"key": "status", "oldValue": issue["status"], "newValue": status})
    _log(issue, *diffs)
    issue |= {"status": status, "resolution": resolution, "issueStatus": issue_status}
    return {"issue": _issue_json(issue, False)}


# ----- Hotspots -----


def _hotspot(fake: FakeSonarQube, key: str) -> dict[str, Any]:
    if key not in fake.store.hotspots:
        raise ApiError(404, f"Hotspot '{key}' does not exist")
    return fake.store.hotspots[key]


def _hotspot_json(h: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in h.items() if k not in ("comments", "assignee", "branch") and v is not None} | (
        {"assignee": h["assignee"]} if h["assignee"] else {}
    )


@route("GET", "/api/hotspots/search")
def hotspots_search(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Searches security hotspots"""
    project = req.params.get("project") or req.params.get("projectKey")  # 9.9 uses projectKey
    if project:
        projects_of(fake, project, req.params.get("branch"))  # 404 on an unknown application branch
    found = [
        h
        for h in fake.store.hotspots.values()
        if (project in (None, "", h["project"]) or h["project"] in (projects_of(fake, project, req.params.get("branch")) or ()))
        and _in_scope(h, req.params)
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
        {
            "key": uuid.uuid4().hex,
            "login": "admin",
            "htmlText": require(req, "comment"),
            "markdown": req.params["comment"],
            "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S%z"),
        }
    )


@route("POST", "/api/hotspots/assign")
def hotspots_assign(fake: FakeSonarQube, req: Request) -> None:
    """Assigns a hotspot"""
    _hotspot(fake, require(req, "hotspot"))["assignee"] = req.params.get("assignee") or None


def _export_fields(data: dict[str, Any]) -> dict[str, Any]:
    """The export format of a finding has a few more fields than the search one"""
    return data | {
        "projectKey": data["project"],
        "createdAt": data["creationDate"],
        "updatedAt": data["updateDate"],
        "ruleReference": data.get("rule", data.get("ruleKey")),
        "lineNumber": data.get("line", 0),
    }


@route("GET", "/api/projects/export_findings")
def projects_export_findings(fake: FakeSonarQube, req: Request) -> dict[str, Any]:
    """Exports all issues and hotspots of a project in one call"""
    project = require(req, "project")
    out = [_export_fields(_issue_json(i, True)) for i in fake.store.issues.values() if i["project"] == project and _in_scope(i, req.params)]
    out += [
        _export_fields(_hotspot_json(h) | {"type": "SECURITY_HOTSPOT"})
        for h in fake.store.hotspots.values()
        if h["project"] == project and _in_scope(h, req.params)
    ]
    return {"export_findings": out}
