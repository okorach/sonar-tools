# fake_sq - a fake SonarQube Server for unit tests

A hand-rolled, stateful, in-memory SonarQube. It replaces `requests.get/post/patch/delete`
(the functions `sonar.platform.Platform` calls) so tests need no SonarQube instance and no socket.
Requests to any host that has no fake installed raise `requests.ConnectionError`.

## Use

```python
from fake_sq import FakeSonarQube, install
from sonar import platform

fake = FakeSonarQube("latest")  # a profile of fake_sq/profiles.py
with install(fake):
    sq = platform.Platform(url=fake.url, token=fake.token)
    assert sq.edition() == "enterprise"
```

In test files use the `fake_sq` fixture (see `conftest.py`): it yields a fake already installed, for the
profile chosen with `--platform`, and a `fake_platform` fixture giving a connected `Platform`.

## Add an API

Register a handler in `fake_sq/routes.py` (or another module imported by `__init__.py`):

```python
@route("GET", "/api/foo/search", since=(10, 0, 0), editions=("enterprise", "datacenter"))
def foo_search(fake, req):
    return paginate(req, "foos", list(fake.store.foos.values()))
```

- Return a `dict`/`list` (JSON), a `str` (text/plain) or `None` (204).
- Raise `ApiError(status, message)` for errors; the message is what SonarQube would say, because
  `Platform` maps messages (`not found`, `already exists`...) to sonar-tools exceptions.
- `since`/`until` (versions) and `editions` make the API answer `Unknown url` (404) where SonarQube does.
- State lives in `fake.store` (`Store` dataclass); add fields there. Seed it in tests or fixtures.

## Add a platform profile

Add a `Profile` to `PROFILES` in `fake_sq/profiles.py`. The name must match a `--platform` value.

## Platform profiles and CI

The profiles `99` (9.9.9), `20251` (2025.1.5), `20261` (2026.1.2), `latest` (2026.5.0) are Enterprise Edition and `cb` is the latest Community Build.
Choose one with `pytest --mock --platform <profile>`. The `mock-tests` job of `.github/workflows/build.yml` runs the mock tests on every profile
in parallel, with a 10 minute timeout. Coverage reported to SonarQube Cloud comes from the `latest` run of the `scan` job.
