"""Unit tests of the API rate limiter"""

import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from email.utils import format_datetime
from unittest.mock import MagicMock, patch

import pytest
import requests

from cli import options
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


def test_pause_end_is_spread_by_jitter() -> None:
    """After a pause, waiting threads must not all resume at the same instant"""
    limiter = rate_limiter.RateLimiter(jitter=1.0)
    limiter.pause(0.2)
    stamps: list[float] = []

    def worker() -> None:
        limiter.acquire()
        stamps.append(time.monotonic())

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)
    assert len(stamps) == 8  # noqa: PLR2004
    assert max(stamps) - min(stamps) > 0.05  # noqa: PLR2004


def test_pause_without_jitter_is_exact() -> None:
    limiter = rate_limiter.RateLimiter(jitter=0)
    limiter.pause(0.2)
    start = time.monotonic()
    limiter.acquire()
    assert 0.15 <= time.monotonic() - start < 0.5  # noqa: PLR2004


def test_get_limiter_is_process_wide() -> None:
    assert rate_limiter.get_limiter() is rate_limiter.get_limiter()


def test_retry_delay_honors_retry_after() -> None:
    assert rate_limiter.retry_delay("45", 0) == 45  # noqa: PLR2004
    assert rate_limiter.retry_delay("1.5", 2) == 1.5  # noqa: PLR2004
    assert rate_limiter.retry_delay("99999", 0) == rate_limiter.MAX_RETRY_AFTER


def test_retry_delay_http_date() -> None:
    date = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=60), usegmt=True)
    assert 55 <= rate_limiter.retry_delay(date, 0) <= 60  # noqa: PLR2004


def test_retry_delay_edge_values() -> None:
    assert rate_limiter.retry_delay("0", 1) == rate_limiter.MIN_RETRY_AFTER
    assert rate_limiter.retry_delay("nan", 1) == rate_limiter.RETRY_DELAYS[1]
    assert rate_limiter.retry_delay("inf", 1) == rate_limiter.RETRY_DELAYS[1]


def test_retry_delay_fallback() -> None:
    for attempt, expected in enumerate(rate_limiter.RETRY_DELAYS):
        assert rate_limiter.retry_delay(None, attempt) == expected
        assert rate_limiter.retry_delay("garbage", attempt) == expected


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


def test_429_retry_after_header_has_priority() -> None:
    """Retry-After on a 429 is used as pause instead of the default delay"""
    endpoint = platform.Platform(url="https://sonarcloud.io", token="fake", org="myorg")
    r429 = _response(429)
    r429.headers["Retry-After"] = "7"
    request = MagicMock(side_effect=[r429, _response(200)])
    request.__name__ = "get"
    with patch.object(rate_limiter.RateLimiter, "pause") as mock_pause, patch.object(rate_limiter.RateLimiter, "acquire"):
        endpoint._Platform__run_request(request, "issues/search")
    assert [c.args[0] for c in mock_pause.call_args_list] == [7]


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


def test_set_max_calls_scales_resume_threshold() -> None:
    limiter = rate_limiter.RateLimiter()
    limiter.set_max_calls(800)
    assert (limiter.max_calls, limiter.resume_calls) == (800, 750)  # noqa: PLR2004
    limiter.set_max_calls(1)
    assert (limiter.max_calls, limiter.resume_calls) == (1, 1)


def test_set_max_calls_overrides_process_limiter() -> None:
    limiter = rate_limiter.get_limiter()
    saved = (limiter.max_calls, limiter.resume_calls)
    try:
        rate_limiter.set_max_calls(100)
        assert rate_limiter.get_limiter().max_calls == 100  # noqa: PLR2004
        with pytest.raises(ValueError):
            rate_limiter.set_max_calls(0)
    finally:
        limiter.max_calls, limiter.resume_calls = saved


def test_rate_limiting_cli_option() -> None:
    limiter = rate_limiter.get_limiter()
    saved = (limiter.max_calls, limiter.resume_calls)
    try:
        for value, ok in (("500", True), ("0", False), ("-3", False)):
            parser = options.set_common_args("test")
            with patch.object(
                sys, "argv", ["sonar-tools", "-t", "squ_" + "a" * 40, "-u", "http://localhost:9000", "--skipVersionCheck", "--rate_limiting", value]
            ):
                if ok:
                    options.parse_and_check(parser, verify_token=False)
                    assert limiter.max_calls == int(value)
                else:
                    with pytest.raises(options.ArgumentsError):
                        options.parse_and_check(parser, verify_token=False)
    finally:
        limiter.max_calls, limiter.resume_calls = saved


def test_never_exceeds_max_calls_with_many_threads() -> None:
    """8 threads share one limiter and do 80 calls in total: in no sliding window there may be more than max_calls calls"""
    max_calls, window, nb_threads, calls_per_thread = 20, 1.0, 8, 10
    limiter = rate_limiter.RateLimiter(max_calls=max_calls, resume_calls=15, window=window)
    stamps: list[float] = []

    def worker() -> None:
        for _ in range(calls_per_thread):
            limiter.acquire()
            stamps.append(time.monotonic())

    threads = [threading.Thread(target=worker) for _ in range(nb_threads)]
    start = time.monotonic()
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert not any(t.is_alive() for t in threads), "Threads are stuck"
    assert len(stamps) == nb_threads * calls_per_thread
    assert time.monotonic() - start >= window  # The limiter did throttle
    # Timestamps are taken slightly after the limiter's own, so check on a slightly shorter window to absorb scheduling jitter
    stamps.sort()
    check_window = window - 0.15
    for i, t0 in enumerate(stamps):
        in_window = sum(1 for t in stamps[i:] if t < t0 + check_window)
        assert in_window <= max_calls, f"{in_window} calls in {check_window}s starting at index {i}"


def _page_size_requests(statuses: list[int]) -> MagicMock:
    request = MagicMock(side_effect=[_response(s) for s in statuses])
    request.__name__ = "get"
    return request


@patch.object(rate_limiter.RateLimiter, "acquire")
def test_5xx_reduces_page_size_until_success(_acq: MagicMock) -> None:
    """HTTP 502 with ps=500 is retried with page sizes 200, 100 then 50. The reduced size is kept for next requests"""
    endpoint = platform.Platform(url="https://sonarcloud.io", token="fake", org="myorg")
    request = _page_size_requests([502, 500, 503, 200])
    r = endpoint._Platform__run_request(request, "issues/search", {"ps": 500, "p": 1})
    assert r.status_code == 200  # noqa: PLR2004
    assert [c.kwargs["params"]["ps"] for c in request.call_args_list] == [500, 200, 100, 50]
    request = _page_size_requests([200])
    endpoint._Platform__run_request(request, "projects/search", {"ps": 500, "pageSize": 500})
    assert request.call_args.kwargs["params"]["ps"] == 50  # noqa: PLR2004
    assert request.call_args.kwargs["params"]["pageSize"] == 50  # noqa: PLR2004


@patch.object(rate_limiter.RateLimiter, "acquire")
def test_5xx_at_smallest_page_size_is_final(_acq: MagicMock) -> None:
    """HTTP 5xx persisting down to a page size of 50 is a final error, with no more retry"""
    endpoint = platform.Platform(url="https://sonarcloud.io", token="fake", org="myorg")
    request = MagicMock(return_value=_response(502))
    request.__name__ = "get"
    with pytest.raises(exceptions.SonarException):
        endpoint._Platform__run_request(request, "issues/search", {"ps": 500})
    assert request.call_count == 4  # noqa: PLR2004


@patch.object(rate_limiter.RateLimiter, "acquire")
def test_5xx_without_page_size_is_not_retried(_acq: MagicMock) -> None:
    """HTTP 5xx on an API call without page size is not retried"""
    endpoint = platform.Platform(url="https://sonarcloud.io", token="fake", org="myorg")
    request = MagicMock(return_value=_response(500))
    request.__name__ = "get"
    with pytest.raises(exceptions.SonarException):
        endpoint._Platform__run_request(request, "system/health")
    assert request.call_count == 1
