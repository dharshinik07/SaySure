"""Production middleware: security headers, rate limits, request IDs, access logs and clean error pages.

- Headers: a strict Content-Security-Policy (own scripts only; Google Fonts allowed), no framing,
  no referrer, microphone allowed only for this site, HSTS when served over HTTPS.
- Rate limits per client IP (token buckets, in memory): heavier limits on endpoints that call AI
  services or process files, so one client can't run up costs or starve others.
- Every response carries an X-Request-ID; logs record method, path, status and time only
  (never document text, questions or keys).
- Unexpected errors return a short JSON message with the request ID instead of a stack trace.
"""
from __future__ import annotations

import json
import logging
import os
import time
import uuid

log = logging.getLogger("saysure")
if not log.handlers:
    h = logging.StreamHandler()
    h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(h)
    log.setLevel(os.getenv("LOG_LEVEL", "INFO").upper())

CSP = ("default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com; "
       "font-src 'self' https://fonts.gstatic.com; img-src 'self' data: blob:; media-src 'self' blob: data:; "
       "connect-src 'self'; worker-src 'self'; manifest-src 'self'; object-src 'none'; base-uri 'self'; "
       "form-action 'self'; frame-ancestors 'none'")

HEAVY = ("/api/documents", "/api/verbal", "/api/transcribe", "/api/tts", "/analyze", "/ask", "/walkthrough",
         "/compare", "/quiz", "/language", "/role", "/api/settings/ai")


class _Bucket:
    __slots__ = ("tokens", "updated")

    def __init__(self, tokens: float):
        self.tokens, self.updated = tokens, time.monotonic()


class Limiter:
    def __init__(self, per_minute: int):
        self.rate = per_minute / 60.0
        self.cap = float(per_minute)
        self.buckets: dict[str, _Bucket] = {}

    def allow(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        b = self.buckets.get(key)
        if b is None:
            if len(self.buckets) > 20_000:  # forget idle clients
                self.buckets = {k: v for k, v in self.buckets.items() if now - v.updated < 300}
            b = self.buckets[key] = _Bucket(self.cap)
        b.tokens = min(self.cap, b.tokens + (now - b.updated) * self.rate)
        b.updated = now
        if b.tokens >= 1:
            b.tokens -= 1
            return True, 0
        return False, int((1 - b.tokens) / self.rate) + 1


def client_ip(scope) -> str:
    headers = dict(scope.get("headers") or [])
    fwd = headers.get(b"x-forwarded-for", b"").decode("latin-1").split(",")[0].strip()
    if fwd and os.getenv("TRUST_PROXY", "1") == "1":
        return fwd
    client = scope.get("client")
    return client[0] if client else "unknown"


class ProductionMiddleware:
    def __init__(self, app, per_minute: int | None = None, heavy_per_minute: int | None = None):
        self.app = app
        self.general = Limiter(per_minute or int(os.getenv("RATE_LIMIT_PER_MIN", "240")))
        self.heavy = Limiter(heavy_per_minute or int(os.getenv("RATE_LIMIT_HEAVY_PER_MIN", "40")))

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        rid = uuid.uuid4().hex[:12]
        path = scope.get("path", "")
        method = scope.get("method", "GET")
        start = time.perf_counter()
        status_holder = {"code": 500}
        https = scope.get("scheme") == "https" or dict(scope.get("headers") or []).get(b"x-forwarded-proto") == b"https"

        if path.startswith("/api/") and method != "GET":
            ip = client_ip(scope)
            limiter = self.heavy if any(h in path for h in HEAVY) else self.general
            ok, wait = limiter.allow(f"{ip}:{'h' if limiter is self.heavy else 'g'}")
            if not ok:
                body = json.dumps({"error": f"Too many requests. Please wait {wait} seconds and try again."}).encode()
                await send({"type": "http.response.start", "status": 429, "headers": [
                    (b"content-type", b"application/json"), (b"retry-after", str(wait).encode()),
                    (b"x-request-id", rid.encode())]})
                await send({"type": "http.response.body", "body": body})
                log.warning("rate_limited %s %s ip=%s", method, path, ip)
                return

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                status_holder["code"] = message["status"]
                headers = list(message.get("headers", []))
                extra = [
                    (b"x-request-id", rid.encode()),
                    (b"x-content-type-options", b"nosniff"),
                    (b"referrer-policy", b"no-referrer"),
                    (b"x-frame-options", b"DENY"),
                    (b"permissions-policy", b"microphone=(self), camera=(self), geolocation=()"),
                    (b"cross-origin-opener-policy", b"same-origin"),
                ]
                ctype = next((v for k, v in headers if k.lower() == b"content-type"), b"")
                if b"text/html" in ctype:
                    extra.append((b"content-security-policy", CSP.encode()))
                if path.startswith("/api/"):
                    extra.append((b"cache-control", b"no-store"))
                elif path == "/" or path.startswith("/static/"):
                    # revalidate (cheap 304s via ETag) so a redeploy never leaves an old script or stylesheet running
                    extra.append((b"cache-control", b"no-cache"))
                if https:
                    extra.append((b"strict-transport-security", b"max-age=31536000; includeSubDomains"))
                existing = {k.lower() for k, _ in headers}
                message["headers"] = headers + [(k, v) for k, v in extra if k not in existing]
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception:
            log.exception("error %s %s rid=%s", method, path, rid)
            body = json.dumps({"error": f"Something went wrong on our side. Please try again (reference {rid})."}).encode()
            try:
                await send({"type": "http.response.start", "status": 500, "headers": [
                    (b"content-type", b"application/json"), (b"x-request-id", rid.encode())]})
                await send({"type": "http.response.body", "body": body})
            except Exception:
                pass
            status_holder["code"] = 500
        finally:
            if path.startswith("/api/"):
                log.info("%s %s %s %dms rid=%s", method, path, status_holder["code"],
                         int((time.perf_counter() - start) * 1000), rid)
