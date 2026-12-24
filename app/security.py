"""Bounded single-process login throttling and request body limits."""
from collections import deque
from contextlib import contextmanager
from threading import BoundedSemaphore, Lock
from time import monotonic

from fastapi import HTTPException
from starlette.responses import JSONResponse

_inference_slot = BoundedSemaphore(1)


@contextmanager
def inference_slot():
    if not _inference_slot.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Local inference is busy",
                            headers={"Retry-After": "5"})
    try:
        yield
    finally:
        _inference_slot.release()


class LoginLimiter:
    def __init__(self, per_client=10, global_limit=60, window=60, max_clients=4096):
        self.per_client, self.global_limit = per_client, global_limit
        self.window, self.max_clients = window, max_clients
        self.clients = {}
        self.all_attempts = deque()
        self.lock = Lock()

    def allow(self, client):
        now = monotonic()
        cutoff = now - self.window
        with self.lock:
            while self.all_attempts and self.all_attempts[0] <= cutoff:
                self.all_attempts.popleft()
            for key in list(self.clients):
                attempts = self.clients[key]
                while attempts and attempts[0] <= cutoff:
                    attempts.popleft()
                if not attempts:
                    del self.clients[key]
            if len(self.all_attempts) >= self.global_limit:
                return False
            if client not in self.clients and len(self.clients) >= self.max_clients:
                return False
            attempts = self.clients.setdefault(client, deque())
            if len(attempts) >= self.per_client:
                return False
            attempts.append(now)
            self.all_attempts.append(now)
            return True


class BodyLimitMiddleware:
    """Bound bodies before JSON parsing, including chunked requests."""
    def __init__(self, app, max_bytes=2 * 1024 * 1024):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] not in {"POST", "PUT", "PATCH"}:
            return await self.app(scope, receive, send)
        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body.extend(message.get("body", b""))
            if len(body) > self.max_bytes:
                response = JSONResponse({"detail": "Request body too large"}, status_code=413)
                return await response(scope, receive, send)
            if not message.get("more_body", False):
                break
        sent = False

        async def replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        return await self.app(scope, replay, send)
