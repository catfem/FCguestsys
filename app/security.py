"""Admin authentication helpers."""

from __future__ import annotations

import hmac
import threading
import time
from collections import defaultdict, deque


def credentials_match(username: str, password: str, expected_user: str, expected_pass: str) -> bool:
    """Constant-time comparison of both fields (evaluated together to avoid timing leaks)."""
    user_ok = hmac.compare_digest(username.encode(), expected_user.encode())
    pass_ok = hmac.compare_digest(password.encode(), expected_pass.encode())
    return user_ok and pass_ok


class LoginThrottle:
    """Blocks a client after too many failed logins within a sliding window."""

    def __init__(self, max_failures: int = 5, window_seconds: float = 300) -> None:
        self.max_failures = max_failures
        self.window = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def is_blocked(self, client: str) -> bool:
        with self._lock:
            return len(self._prune(client)) >= self.max_failures

    def record_failure(self, client: str) -> None:
        with self._lock:
            self._prune(client).append(time.monotonic())

    def reset(self, client: str) -> None:
        with self._lock:
            self._failures.pop(client, None)

    def _prune(self, client: str) -> deque[float]:
        attempts = self._failures[client]
        cutoff = time.monotonic() - self.window
        while attempts and attempts[0] < cutoff:
            attempts.popleft()
        return attempts
