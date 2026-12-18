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
"""A hand-rolled, stateful, in-memory fake SonarQube Server.

It plays the role of the SonarQube HTTP endpoint by replacing the requests.get/post/patch/delete functions
that sonar.platform.Platform calls, so that tests run without any SonarQube instance nor any socket.
See fake_sq/README.md for how to extend it.
"""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any, Callable, Iterator, Optional
from unittest.mock import patch
from urllib.parse import parse_qsl, urlsplit

import requests

from .profiles import PROFILES, Profile

_ALL_EDITIONS = ("community", "developer", "enterprise", "datacenter")


class ApiError(Exception):
    """Raised by a route handler to answer with an HTTP error, formatted like SonarQube does"""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class Request:
    """A request received by the fake server"""

    method: str
    path: str  #: eg /api/projects/search
    params: dict[str, str]  #: query string and form parameters merged
    body: Any = None  #: parsed JSON body, if any
    token: Optional[str] = None
    path_params: dict[str, str] = field(default_factory=dict)  #: values of the {placeholders} of a pattern route
    multi: dict[str, list[str]] = field(default_factory=dict)  #: every value of each parameter, for the repeated ones


@dataclass
class Route:
    """A route handler and the platforms it exists on"""

    handler: Callable[[FakeSonarQube, Request], Any]
    since: tuple[int, ...] = (0,)  #: First version having the API
    until: Optional[tuple[int, ...]] = None  #: First version NOT having the API anymore
    editions: tuple[str, ...] = _ALL_EDITIONS


ROUTES: dict[tuple[str, str], Route] = {}
PATTERN_ROUTES: list[tuple[str, re.Pattern[str], Route]] = []  #: routes whose path has {placeholders}
SEEDERS: list[Callable[[FakeSonarQube], None]] = []


def seeder(func: Callable[[FakeSonarQube], None]) -> Callable[[FakeSonarQube], None]:
    """Decorator registering a function that populates a new fake with its initial data (depending on its profile)"""
    SEEDERS.append(func)
    return func


def route(
    method: str, path: str, since: tuple[int, ...] = (0,), until: Optional[tuple[int, ...]] = None, editions: tuple[str, ...] = _ALL_EDITIONS
) -> Callable:
    """Decorator registering a handler for an API. Where the API does not exist (version, edition), the fake answers like
    SonarQube does for an unknown URL. The handler returns a dict/list (JSON), a str (text/plain) or None (empty 204)"""

    def decorator(func: Callable) -> Callable:
        r = Route(func, since, until, editions)
        if "{" in path:
            PATTERN_ROUTES.append((method.upper(), re.compile("^" + re.sub(r"\{(\w+)\}", r"(?P<\1>[^/]+)", path) + "$"), r))
        else:
            ROUTES[(method.upper(), path)] = r
        return func

    return decorator


class FakeResponse:
    """The subset of requests.Response used by sonar-tools"""

    def __init__(self, status_code: int, text: str, request_url: str, content_type: str = "application/json") -> None:
        self.status_code = status_code
        self.text = text
        self.content = text.encode("utf-8")
        self.headers = {"Content-Type": content_type}
        self.history: list[FakeResponse] = []
        self.url = request_url
        self.reason = HTTPStatus(status_code).phrase if status_code in iter(HTTPStatus) else ""
        self.request = requests.Request("GET", request_url).prepare()

    @property
    def ok(self) -> bool:
        """True if the status is not an error"""
        return self.status_code < 400

    def json(self) -> Any:
        """Returns the parsed body"""
        return json.loads(self.text)

    def raise_for_status(self) -> None:
        """Raises HTTPError for 4xx and 5xx, like requests does"""
        if not self.ok:
            raise requests.HTTPError(f"{self.status_code} Error for url: {self.url}", response=self)  # type: ignore[arg-type]


SYNC_TOKEN = "squ_" + "0" * 36 + "2" * 4  #: token of the (not listed) account dedicated to findings sync


@dataclass
class Store:
    """The state of the fake platform. Handlers read and write it; tests can seed it"""

    projects: dict[str, dict[str, Any]] = field(default_factory=dict)
    settings: dict[str, str] = field(default_factory=dict)
    users: dict[str, dict[str, Any]] = field(default_factory=dict)  #: by login
    groups: dict[str, dict[str, Any]] = field(default_factory=dict)  #: by name
    user_tokens: dict[str, dict[str, dict[str, Any]]] = field(default_factory=dict)  #: login -> token name -> token
    webhooks: dict[str, dict[str, Any]] = field(default_factory=dict)  #: by key
    devops: dict[str, dict[str, Any]] = field(default_factory=dict)  #: DevOps platform definitions by key
    tokens: set[str] = field(default_factory=lambda: {"squ_" + "0" * 36 + "1" * 4, SYNC_TOKEN})  #: a valid SQS user token format (44 characters)
    quality_gates: dict[str, dict[str, Any]] = field(default_factory=dict)  #: by name
    quality_profiles: dict[str, dict[str, Any]] = field(default_factory=dict)  #: by key
    languages: dict[str, str] = field(default_factory=dict)  #: language key -> name
    applications: dict[str, dict[str, Any]] = field(default_factory=dict)  #: by key
    portfolios: dict[str, dict[str, Any]] = field(default_factory=dict)  #: by key (including sub portfolios)
    perms: dict[str, dict[str, dict[str, set[str]]]] = field(
        default_factory=dict
    )  #: component key ("" = global) -> users|groups -> name -> permissions
    templates: dict[str, dict[str, Any]] = field(default_factory=dict)  #: permission templates by id
    default_templates: dict[str, str] = field(default_factory=dict)  #: qualifier -> template id
    permissions: dict[str, dict[str, set[str]]] = field(default_factory=dict)  #: "<kind>:<object>" -> {"users": {...}, "groups": {...}}
    mqr_mode: str = "MQR"
    issues: dict[str, dict[str, Any]] = field(default_factory=dict)  #: by key
    hotspots: dict[str, dict[str, Any]] = field(default_factory=dict)  #: by key
    rules: dict[str, dict[str, Any]] = field(default_factory=dict)  #: by key
    project_settings: dict[str, dict[str, Any]] = field(default_factory=dict)  #: project key -> setting key -> value
    counter: int = 0  #: to generate unique ids

    def next_id(self) -> int:
        """Returns a new unique id"""
        self.counter += 1
        return self.counter


class FakeSonarQube:
    """A fake SonarQube Server of a given profile"""

    def __init__(self, profile: Profile | str = "latest") -> None:
        self.profile: Profile = PROFILES[profile] if isinstance(profile, str) else profile
        self.store = Store()
        self.requests: list[Request] = []  #: Every request received, in order, for tests to assert on
        for seed in SEEDERS:
            seed(self)

    @property
    def url(self) -> str:
        """The URL to give to sonar.platform.Platform"""
        return self.profile.url

    @property
    def token(self) -> str:
        """A valid token for this fake"""
        return "squ_" + "0" * 36 + "1" * 4

    @property
    def sync_token(self) -> str:
        """A valid token of a non admin account, like the one sonar-findings-sync must use"""
        return SYNC_TOKEN

    @property
    def version(self) -> tuple[int, int, int]:
        """The fake version"""
        return self.profile.version

    @property
    def edition(self) -> str:
        """The fake edition"""
        return self.profile.edition

    def handle(
        self, method: str, url: str, params: Any = None, data: Any = None, headers: Optional[dict[str, str]] = None, auth: Any = None
    ) -> FakeResponse:
        """Answers an HTTP request"""
        parts = urlsplit(url)
        query = dict(parse_qsl(parts.query))
        multi: dict[str, list[str]] = {}
        if isinstance(params, str):
            params = parse_qsl(params)
        if isinstance(params, (list, tuple)):
            for k, v in params:
                multi.setdefault(k, []).append(str(v))
        if isinstance(params, dict):
            query |= {k: ",".join(map(str, v)) if isinstance(v, (list, tuple)) else str(v) for k, v in params.items() if v is not None}
        elif isinstance(params, (list, tuple)):
            for k, v in params:
                if v is not None:
                    query[k] = f"{query[k]},{v}" if k in query and k in ("values", "fieldValues") else str(v)
        body = None
        if isinstance(data, (str, bytes)) and data:
            try:
                body = json.loads(data)
            except ValueError:
                query |= dict(parse_qsl(data if isinstance(data, str) else data.decode("utf-8")))
        elif isinstance(data, dict):
            query |= {k: str(v) for k, v in data.items() if v is not None}
        authz = (headers or {}).get("Authorization", "")
        token = authz.removeprefix("Bearer ") if authz.startswith("Bearer ") else (auth[0] if auth else None)
        req = Request(method.upper(), parts.path, query, body, token, multi=multi)
        self.requests.append(req)
        try:
            return self._dispatch(req, url)
        except ApiError as e:
            return FakeResponse(e.status, json.dumps({"errors": [{"msg": e.message}]}), url)

    def _dispatch(self, req: Request, url: str) -> FakeResponse:
        """Finds the route and runs it"""
        if req.path != "/api/server/version" and req.token not in self.store.tokens:
            raise ApiError(401, "Invalid token")
        r = ROUTES.get((req.method, req.path))
        if r is None:
            for method, pattern, candidate in PATTERN_ROUTES:
                if method == req.method and (m := pattern.match(req.path)) and self._available(candidate):
                    r, req.path_params = candidate, m.groupdict()
                    break
        if r is None or not self._available(r):
            raise ApiError(404, f"Unknown url : {req.path}")
        result = r.handler(self, req)
        if result is None:
            return FakeResponse(204, "", url)
        if isinstance(result, str):
            return FakeResponse(200, result, url, content_type="text/plain")
        return FakeResponse(200, json.dumps(result), url)

    def _available(self, r: Route) -> bool:
        """Whether a route exists on this fake's version and edition"""
        return self.version >= r.since and (r.until is None or self.version < r.until) and self.edition in r.editions

    @contextmanager
    def installed(self) -> Iterator[FakeSonarQube]:
        """Context manager making requests to this fake's URL be answered by it. Requests to any other host fail:
        a test never reaches a real network."""
        with install(self):
            yield self


_INSTALLED: dict[str, FakeSonarQube] = {}


def _make_request_func(method: str) -> Callable[..., FakeResponse]:
    def _request(url: str, **kwargs: Any) -> FakeResponse:
        parts = urlsplit(url)
        fake = _INSTALLED.get(f"{parts.scheme}://{parts.netloc}".lower())
        if fake is None:
            raise requests.ConnectionError(f"No fake SonarQube installed for {url}: tests must not use the network")
        return fake.handle(method, url, params=kwargs.get("params"), data=kwargs.get("data"), headers=kwargs.get("headers"), auth=kwargs.get("auth"))

    return _request


@contextmanager
def install(*fakes: FakeSonarQube) -> Iterator[None]:
    """Replaces requests.get/post/patch/delete so that fake servers answer. Nesting-safe."""
    previous = dict(_INSTALLED)
    _INSTALLED.update({f.url.lower(): f for f in fakes})
    try:
        with (
            patch.object(requests, "get", _make_request_func("GET")),
            patch.object(requests, "post", _make_request_func("POST")),
            patch.object(requests, "patch", _make_request_func("PATCH")),
            patch.object(requests, "delete", _make_request_func("DELETE")),
        ):
            yield
    finally:
        _INSTALLED.clear()
        _INSTALLED.update(previous)
