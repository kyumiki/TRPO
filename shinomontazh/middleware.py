"""Два middleware по требованию ЛР №4: 429 TOO_MANY_REQUESTS и 403 FORBIDDEN.

Порядок выполнения: сначала RateLimitMiddleware, затем AccessMiddleware
(как на диаграмме последовательности №2 в ТЗ).
"""
import os
import math
import re
import time
from collections import deque

from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from . import config
from .errors import error_response
from .security import load_logged_in_account


class RateLimitMiddleware(BaseHTTPMiddleware):
    """429: скользящее окно запросов для каждого IP. Счётчики хранятся в памяти процесса."""

    def __init__(self, app):
        super().__init__(app)
        self.hits: dict[str, deque] = {}
        self.next_cleanup = 0.0

    @staticmethod
    def client_ip(request) -> str:
        if config.TRUST_PROXY:
            # За прокси хостинга: сначала заголовок Cloudflare, затем первый адрес цепочки.
            # На Vercel заголовок Cloudflare может подделать сам клиент, поэтому он не читается.
            cloudflare = None if os.getenv("VERCEL") else request.headers.get("cf-connecting-ip")
            forwarded = cloudflare or request.headers.get("x-forwarded-for")
            if forwarded:
                return forwarded.split(",")[0].strip()
        return request.client.host if request.client else "unknown"

    async def dispatch(self, request, call_next):
        now = time.monotonic()
        window = config.RATE_LIMIT_WINDOW
        if now >= self.next_cleanup:
            self.hits = {ip: q for ip, q in self.hits.items() if q and q[-1] > now - window}
            self.next_cleanup = now + window
        hits = self.hits.setdefault(self.client_ip(request), deque())
        while hits and hits[0] <= now - window:
            hits.popleft()
        if len(hits) >= config.RATE_LIMIT:
            retry_after = max(1, math.ceil(hits[0] + window - now)) if hits else window
            return error_response("TOO_MANY_REQUESTS", headers={"Retry-After": str(retry_after)})
        hits.append(now)
        return await call_next(request)


GUEST = "GUEST_ONLY"
ALL = ("USER", "OPERATOR", "ADMIN")
STAFF = ("OPERATOR", "ADMIN")
ADMIN = ("ADMIN",)
ID = "[^/]+"


def rule(method: str, path: str, roles):
    return method, re.compile("/api/v1" + path), roles


# Матрица прав из ЛР №1. Проверки «свой / чужой объект» выполняются в обработчиках,
# потому что для них нужно сначала прочитать сам объект из БД.
ACCESS_RULES = [
    rule("POST", "/auth/(login|register|confirm-email|password-reset)", GUEST),
    rule("GET", "/account", ALL),
    rule("POST", "/auth/logout", ALL),
    rule("POST", "/services", ADMIN),
    rule("PATCH", f"/services/{ID}", ADMIN),
    rule("DELETE", f"/services/{ID}", ADMIN),
    rule("GET", "/orders", ALL),
    rule("POST", "/orders", ALL),
    rule("GET", f"/orders/{ID}", ALL),
    rule("PATCH", f"/orders/{ID}", ALL),
    rule("DELETE", f"/orders/{ID}", ADMIN),
    rule("PATCH", f"/orders/{ID}/status", STAFF),
    rule("POST", f"/orders/{ID}/cancel", ("USER",)),
    rule("GET", f"/orders/{ID}/items", ALL),
    rule("POST", f"/orders/{ID}/items", ALL),
    rule("GET", f"/orders/{ID}/items/{ID}", ALL),
    rule("PATCH", f"/orders/{ID}/items/{ID}", ALL),
    rule("DELETE", f"/orders/{ID}/items/{ID}", ALL),
    rule("GET", "/users", STAFF),
    rule("POST", "/users", ADMIN),
    rule("GET", f"/users/{ID}", STAFF),
    rule("PATCH", f"/users/{ID}", STAFF),
    rule("PATCH", f"/users/{ID}/block", ADMIN),
]


class AccessMiddleware(BaseHTTPMiddleware):
    """403: проверка роли по таблице ACCESS_RULES (и 401, если вход не выполнен)."""

    async def dispatch(self, request, call_next):
        path = request.scope["path"]
        roles = next(
            (r for method, pattern, r in ACCESS_RULES
             if method == request.method and pattern.fullmatch(path)),
            None,
        )
        account = None
        if path.startswith("/api/v1/"):
            account = await run_in_threadpool(load_logged_in_account, request.headers.get("x-user-id"))
        request.state.account = account

        if roles == GUEST:
            if account:
                return error_response("ALREADY_AUTHENTICATED")
        elif roles:
            if not account:
                return error_response("UNAUTHORIZED")
            if account["role"] not in roles:
                return error_response("FORBIDDEN")
        return await call_next(request)
