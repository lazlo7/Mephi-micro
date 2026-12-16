import os
from time import monotonic

from prometheus_client import Counter, Histogram
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

requests = Counter("http_requests_total", "API responses", ["method", "endpoint", "status"])
latency = Histogram(
    "http_request_duration_seconds", "API response time", ["method", "endpoint"],
    buckets=(0.0001, 0.0005, 0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1, 5),
)


class ApiMiddleware:
    rate = 1000
    burst = 5000

    def __init__(self, app: ASGIApp):
        self.app = app
        self.enabled = os.getenv("RATE_LIMIT_ENABLED", "true").lower() != "false"
        self.tokens = self.burst
        self.updated = monotonic()

    def allow(self, now: float) -> bool:
        self.tokens = min(self.burst, self.tokens + (now - self.updated) * self.rate)
        self.updated = now
        if self.tokens < 1:
            return False
        self.tokens -= 1
        return True

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api/"):
            await self.app(scope, receive, send)
            return

        start = monotonic()
        recorded = False
        method = scope["method"]
        path = scope["path"].rstrip("/")
        endpoint = "/api/users" if path == "/api/users" else "other"
        if path.startswith("/api/users/") and path.count("/") == 3:
            endpoint = "/api/users/{user_id}"

        def record(status: int) -> None:
            requests.labels(method, endpoint, str(status)).inc()
            latency.labels(method, endpoint).observe(monotonic() - start)

        async def capture_status(message: Message) -> None:
            nonlocal recorded
            if message["type"] == "http.response.start":
                record(message["status"])
                recorded = True
            await send(message)

        try:
            if self.enabled and not self.allow(start):
                response = JSONResponse({"detail": "Too many requests"}, status_code=429)
                await response(scope, receive, capture_status)
            else:
                await self.app(scope, receive, capture_status)
        finally:
            if not recorded:
                record(500)
