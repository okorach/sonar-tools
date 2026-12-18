#
# sonar-tools
# Copyright (C) 2026 Olivier Korach
# mailto:olivier.korach AT gmail DOT com
#
# This program is free software; you can redistribute it and/or
# modify it under the terms of the GNU Lesser General Public
# License as published by the Free Software Foundation; either
# version 3 of the License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
# Lesser General Public License for more details.
#
# You should have received a copy of the GNU Lesser General Public License
# along with this program; if not, write to the Free Software Foundation,
# Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301, USA.
#

"""Thread-safe API rate limiter, used against SonarQube Cloud which enforces API rate limits"""

import math
import random
import threading
import time
from collections import deque
from datetime import datetime
from email.utils import parsedate_to_datetime

import sonar.logging as log

WINDOW_SECONDS = 300  # 5 minutes
MAX_CALLS = 8000  # Never exceed this number of calls in the window
RESUME_CALLS = 7500  # Once blocked, resume when below this number of calls in the window
RETRY_DELAYS = (10, 20, 30)  # Successive pauses (seconds) when HTTP 429 is received and no Retry-After header
MAX_RETRY_AFTER = WINDOW_SECONDS  # Upper bound for a pause requested by a Retry-After header
PAUSE_JITTER = 2.0  # Max random extra wait (seconds) per caller when a pause ends, so that waiting threads don't all retry at the same instant
MIN_RETRY_AFTER = 1.0  # Lower bound, so that Retry-After: 0 does not trigger back-to-back retries


class RateLimiter:  # pylint: disable=too-many-instance-attributes
    """Sliding window rate limiter shared by all threads.

    Proactive: once MAX_CALLS calls were made in the last WINDOW_SECONDS, new calls are blocked
    until the number of calls in the window drops below RESUME_CALLS.
    Reactive: pause() blocks all callers for a given delay (used on HTTP 429), each caller waiting a bit more
    by a random jitter so that they don't all resume at the same instant.
    """

    def __init__(
        self, max_calls: int = MAX_CALLS, resume_calls: int = RESUME_CALLS, window: float = WINDOW_SECONDS, jitter: float = PAUSE_JITTER
    ) -> None:
        """Constructor"""
        self.max_calls = max_calls
        self.resume_calls = resume_calls
        self.window = window
        self.jitter = jitter
        self._calls: deque[float] = deque()
        self._blocked = False
        self._paused_until = 0.0
        self._lock = threading.Lock()

    def _purge(self, now: float) -> None:
        while self._calls and self._calls[0] <= now - self.window:
            self._calls.popleft()

    def _wait_time(self, now: float) -> float:
        """Returns how long the caller must wait before issuing a call (0 if it can go). Must hold the lock."""
        self._purge(now)
        if now < self._paused_until:
            # Each caller adds its own random extra wait to avoid a thundering herd when the pause ends
            return self._paused_until - now + random.uniform(0, self.jitter)  # noqa: S311
        if not self._blocked and len(self._calls) >= self.max_calls:
            log.warning("API rate limit threshold (%d calls in %ds) reached, pausing API calls", self.max_calls, int(self.window))
            self._blocked = True
        if self._blocked:
            if len(self._calls) < self.resume_calls:
                self._blocked = False
                return 0.0
            # Wait until enough old calls expire to get below the resume threshold
            return max(self._calls[len(self._calls) - self.resume_calls] + self.window - now, 0.01)
        return 0.0

    def set_max_calls(self, max_calls: int) -> None:
        """Changes the max number of calls per window. The resume threshold keeps the same ratio to the max as the defaults"""
        with self._lock:
            self.max_calls = max_calls
            self.resume_calls = max(1, min(max_calls, round(max_calls * RESUME_CALLS / MAX_CALLS)))

    def acquire(self) -> None:
        """Blocks until a call is allowed, then records it"""
        while True:
            with self._lock:
                now = time.monotonic()
                if (wait := self._wait_time(now)) <= 0:
                    self._calls.append(now)
                    return
            log.debug("Rate limiting: waiting %.1fs before next API call", wait)
            time.sleep(wait)

    def pause(self, seconds: float) -> None:
        """Blocks all callers for the given time (reactive throttling after a HTTP 429)"""
        with self._lock:
            self._paused_until = max(self._paused_until, time.monotonic() + seconds)


_LIMITER: RateLimiter | None = None
_LIMITER_LOCK = threading.Lock()


def get_limiter() -> RateLimiter:
    """Returns the process wide rate limiter (created on first use).
    SonarQube Cloud limits calls per client, regardless of the host name used (<sqc_url> or api.<sqc_url>),
    so a single limiter is shared by all threads and all hosts."""
    global _LIMITER  # noqa: PLW0603
    with _LIMITER_LOCK:
        if _LIMITER is None:
            _LIMITER = RateLimiter()
        return _LIMITER


def set_max_calls(max_calls: int) -> None:
    """Overrides the default max number of calls per window (MAX_CALLS) of the process wide rate limiter"""
    if max_calls < 1:
        raise ValueError(f"Max number of API calls per {int(WINDOW_SECONDS)}s must be strictly positive, got {max_calls}")
    log.info("API rate limiting set to %d calls per %ds (SonarQube Cloud only)", max_calls, int(WINDOW_SECONDS))
    get_limiter().set_max_calls(max_calls)


def retry_delay(retry_after: str | None, attempt: int) -> float:
    """Returns the pause (seconds) to apply after a HTTP 429.
    The Retry-After header (seconds or HTTP date) is honored in priority if present and valid,
    otherwise falls back to RETRY_DELAYS[attempt] (attempt is 0-based)."""
    if retry_after:
        try:
            seconds = float(retry_after)
        except ValueError:
            try:
                dt = parsedate_to_datetime(retry_after)
                seconds = (dt - datetime.now(dt.tzinfo)).total_seconds()
            except (TypeError, ValueError):
                seconds = math.nan
        if math.isfinite(seconds):
            return min(max(seconds, MIN_RETRY_AFTER), MAX_RETRY_AFTER)
        log.debug("Ignoring invalid Retry-After header '%s'", retry_after)
    return RETRY_DELAYS[attempt]
