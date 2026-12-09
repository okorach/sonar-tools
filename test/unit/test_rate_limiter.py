"""Unit tests of the API rate limiter"""

import time
from unittest.mock import MagicMock, patch

import pytest
import requests

from sonar import exceptions, platform
from sonar.util import rate_limiter


def test_no_blocking_below_threshold() -> None:
    limiter = rate_limiter.RateLimiter(max_calls=5, resume_calls=3, window=1)
    start = time.monotonic()
    for _ in range(4):
        limiter.acquire()
    assert time.monotonic() - start < 0.5


def test_blocks_at_max_and_resumes_below_resume_threshold() -> None:
    limiter = rate_limiter.RateLimiter(max_calls=5, resume_calls=3, window=1)
    for _ in range(5):
        limiter.acquire()
    start = time.monotonic()
    limiter.acquire()  # must wait for 3 calls to expire (window of 1s)
    assert time.monotonic() - start >= 0.5


def test_pause_blocks_callers() -> None:
    limiter = rate_limiter.RateLimiter()
    limiter.pause(0.3)
    start = time.monotonic()
    limiter.acquire()
    assert time.monotonic() - start >= 0.25


def test_get_limiter_is_shared_per_host() -> None:
    assert rate_limiter.get_limiter("https://a") is rate_limiter.get_limiter("https://a")
    assert rate_limiter.get_limiter("https://a") is not rate_limiter.get_limiter("https://b")


def _response(status: int) -> requests.Response:
    r = requests.Response()
    r.status_code = status
    r.url = "https://sonarcloud.io/api/test"
    r.request = requests.PreparedRequest()
    r.request.url = r.url
    return r


def test_429_is_retried_with_increasing_pauses() -> None:
    """Mocked SQC: 3 HTTP 429 then a 200. The request must succeed after pauses of 10s, 20s and 30s"""
    endpoint = platform.Platform(url="https://sonarcloud.io", token="fake", org="myorg")
    request = MagicMock(side_effect=[_response(429), _response(429), _response(429), _response(200)])
    request.__name__ = "get"
    with patch.object(rate_limiter.RateLimiter, "pause") as mock_pause, patch.object(rate_limiter.RateLimiter, "acquire") as mock_acquire:
        r = endpoint._Platform__run_request(request, "issues/search")
    assert r.status_code == 200  # noqa: PLR2004
    assert request.call_count == 4  # noqa: PLR2004
    assert [c.args[0] for c in mock_pause.call_args_list] == list(rate_limiter.RETRY_DELAYS)
    assert mock_acquire.call_count == 4  # noqa: PLR2004


def test_429_persisting_raises() -> None:
    """Mocked SQC: 429 forever. After the retries are exhausted the request fails"""
    endpoint = platform.Platform(url="https://sonarcloud.io", token="fake", org="myorg")
    request = MagicMock(return_value=_response(429))
    request.__name__ = "get"
    with patch.object(rate_limiter.RateLimiter, "pause"), patch.object(rate_limiter.RateLimiter, "acquire"):
        with pytest.raises(exceptions.SonarException):
            endpoint._Platform__run_request(request, "issues/search")
    assert request.call_count == len(rate_limiter.RETRY_DELAYS) + 1


def test_no_429_retry_on_non_sqc() -> None:
    """On SonarQube Server a 429 is not retried"""
    with patch.object(platform.Platform, "version", return_value=(2025, 1, 0)):
        endpoint = platform.Platform(url="https://sq.example.com", token="fake")
        request = MagicMock(return_value=_response(429))
        request.__name__ = "get"
        with pytest.raises(exceptions.SonarException):
            endpoint._Platform__run_request(request, "issues/search")
    assert request.call_count == 1
