from __future__ import annotations

import hashlib
import time
from typing import Optional, Sequence

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp

from .models import IdempotencyRecord
from .store import IdempotencyStore, MemoryIdempotencyStore

IDEMPOTENCY_KEY_HEADER = "Idempotency-Key"
_CONFLICT_STATUS = 409


class IdempotencyMiddleware(BaseHTTPMiddleware):
    """
    Starlette / FastAPI middleware that enforces HTTP idempotency via the
    ``Idempotency-Key`` request header (Stripe-style).

    On the **first** request with a given key the response is stored.
    Any **subsequent** request with the same key returns the cached response
    immediately — even if the handler is no longer reachable.

    If a duplicate key arrives **while the first request is still in-flight**
    (concurrent duplicate), the middleware returns ``409 Conflict``.

    Parameters
    ----------
    app:
        The ASGI application.
    store:
        Persistence backend. Defaults to ``MemoryIdempotencyStore``.
        Use a Redis-backed implementation in production.
    ttl_seconds:
        How long a response is cached. Default: 86400 (24 hours).
    methods:
        HTTP methods to enforce idempotency on. Default: POST, PATCH.
    enforce_request_match:
        When True, a duplicate key with a different request body raises 422.
        Recommended — prevents accidental key reuse with a different intent.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        store: Optional[IdempotencyStore] = None,
        ttl_seconds: int = 86_400,
        methods: Sequence[str] = ("POST", "PATCH"),
        enforce_request_match: bool = True,
    ) -> None:
        super().__init__(app)
        self._store = store or MemoryIdempotencyStore()
        self._ttl = ttl_seconds
        self._methods = {m.upper() for m in methods}
        self._enforce_match = enforce_request_match
        self._in_flight: set[str] = set()

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        if request.method not in self._methods:
            return await call_next(request)

        key = request.headers.get(IDEMPOTENCY_KEY_HEADER)
        if not key:
            return await call_next(request)

        body = await request.body()
        request_hash = _hash_request(request.method, str(request.url.path), body)

        # Concurrent duplicate — same key already in-flight
        if key in self._in_flight:
            return Response(
                content=b'{"detail":"A request with this Idempotency-Key is already in progress."}',
                status_code=_CONFLICT_STATUS,
                media_type="application/json",
                headers={IDEMPOTENCY_KEY_HEADER: key},
            )

        existing = await self._store.get(key)
        if existing:
            # Mismatch guard — same key, different request body
            if self._enforce_match and existing.request_hash != request_hash:
                return Response(
                    content=b'{"detail":"Idempotency-Key reused with a different request body."}',
                    status_code=422,
                    media_type="application/json",
                )
            # Replay cached response
            headers = dict(existing.response_headers)
            headers[IDEMPOTENCY_KEY_HEADER] = key
            headers["Idempotency-Replayed"] = "true"
            return Response(
                content=existing.response_body,
                status_code=existing.status_code,
                headers=headers,
                media_type=existing.response_headers.get("content-type", "application/json"),
            )

        # First request — execute and cache the response
        self._in_flight.add(key)
        try:
            response = await call_next(request)
        finally:
            self._in_flight.discard(key)

        response_body = b""
        async for chunk in response.body_iterator:  # type: ignore[attr-defined]
            response_body += chunk if isinstance(chunk, bytes) else chunk.encode()

        safe_headers = {
            k: v for k, v in response.headers.items()
            if k.lower() not in {"transfer-encoding", "content-length"}
        }

        record = IdempotencyRecord(
            key=key,
            request_hash=request_hash,
            status_code=response.status_code,
            response_body=response_body,
            response_headers=safe_headers,
            expires_at=time.time() + self._ttl,
        )
        await self._store.set(record)

        final_headers = dict(safe_headers)
        final_headers[IDEMPOTENCY_KEY_HEADER] = key
        return Response(
            content=response_body,
            status_code=response.status_code,
            headers=final_headers,
            media_type=safe_headers.get("content-type", "application/json"),
        )


def _hash_request(method: str, path: str, body: bytes) -> str:
    return hashlib.sha256(f"{method}:{path}:".encode() + body).hexdigest()
