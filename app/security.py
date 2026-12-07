"""Where a request comes from, and login throttling (passwords: app/services/accounts.py)."""

from __future__ import annotations

import ipaddress
import threading
import time
from collections import defaultdict, deque

from starlette.requests import HTTPConnection

LOOPBACK = {"127.0.0.1", "::1", "localhost"}
# The local network: private IPv4 ranges, this computer, link-local, and IPv6 unique local.
LOCAL_NETWORKS = tuple(
    ipaddress.ip_network(net)
    for net in (
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "::1/128",
        "fc00::/7",
        "fe80::/10",
    )
)
# Headers a Cloudflare Tunnel (CF-Connecting-IP, CF-Ray) or another proxy adds to what it passes on.
# A visitor cannot remove them: Cloudflare sets them on every request.
FORWARDED = ("cf-connecting-ip", "cf-ray", "x-forwarded-for", "x-real-ip", "forwarded")


def came_through_proxy(request: HTTPConnection) -> bool:
    """Whether a tunnel or proxy passed this request on (cloudflared connects from 127.0.0.1)."""
    return any(header in request.headers for header in FORWARDED)


QUICK_TUNNEL_DOMAIN = ".trycloudflare.com"


def through_quick_tunnel(request: HTTPConnection) -> bool:
    """Whether the request came to a quick tunnel's temporary address. cloudflared passes on the
    Host the visitor used (and some proxies say it in X-Forwarded-Host)."""
    for header in ("host", "x-forwarded-host"):
        for value in request.headers.get(header, "").split(","):
            host = value.strip().lower().rsplit(":", 1)[0].rstrip(".")
            if host.endswith(QUICK_TUNNEL_DOMAIN):
                return True
    return False


def on_local_network(request: HTTPConnection) -> bool:
    """A browser at a private address (the workshop network, or this computer), reached directly,
    not through a tunnel or proxy. (Behind a proxy, uvicorn's --proxy-headers has already put the
    visitor's own address in request.client.)"""
    try:
        address = ipaddress.ip_address(request.client.host if request.client else "")
    except ValueError:
        return False
    if address.version == 6 and address.ipv4_mapped:
        address = address.ipv4_mapped
    local = any(address in network for network in LOCAL_NETWORKS)
    return local and not came_through_proxy(request)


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
