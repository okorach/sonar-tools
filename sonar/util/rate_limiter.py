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

import threading
import time
from collections import deque

import sonar.logging as log

WINDOW_SECONDS = 300  # 5 minutes
MAX_CALLS = 8000  # Never exceed this number of calls in the window
RESUME_CALLS = 7500  # Once blocked, resume when below this number of calls in the window
RETRY_DELAYS = (10, 20, 30)  # Successive pauses (seconds) when HTTP 429 is received


class RateLimiter:
    """Sliding window rate limiter shared by all threads.

    Proactive: once MAX_CALLS calls were made in the last WINDOW_SECONDS, new calls are blocked
    until the number of calls in the window drops below RESUME_CALLS.
    Reactive: pause() blocks all callers for a given delay (used on HTTP 429).
    """

    def __init__(self, max_calls: int = MAX_CALLS, resume_calls: int = RESUME_CALLS, window: float = WINDOW_SECONDS) -> None:
        """Constructor"""
        self.max_calls = max_calls
        self.resume_calls = resume_calls
        self.window = window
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
            return self._paused_until - now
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


_LIMITERS: dict[str, RateLimiter] = {}
_LIMITERS_LOCK = threading.Lock()


def get_limiter(key: str) -> RateLimiter:
    """Returns the process wide rate limiter for a given host (created on first use)"""
    with _LIMITERS_LOCK:
        if key not in _LIMITERS:
            _LIMITERS[key] = RateLimiter()
        return _LIMITERS[key]
