"""Per-user request rate limits for the endpoints that cost money or can be abused.

Why: chat, lead enrichment/drafting and voice calls spend LLM or paid-API credit, and
invite acceptance takes a secret token. A buggy client loop, a leaked bearer token or a
script could otherwise burn the whole budget (or guess invite tokens) unchecked.

How: a sliding window per (bucket, user) kept in memory. Over the limit -> HTTP 429 with
a `Retry-After` header.

Limits (read before relying on them):
- State is per process. With N replicas the effective limit is up to N times higher.
  For a hard global limit, put a gateway or Redis-backed limiter in front.
- State resets on restart.
- Set `RATE_LIMIT_DISABLED=true` to turn all limits off (local load tests).
"""

from __future__ import annotations

import os
import time
from collections import deque
from typing import Callable

from fastapi import Depends
from fastapi import HTTPException
from fastapi import status

from auth.supabase import CurrentUser
from auth.supabase import get_current_user


class SlidingWindowLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._hits: dict[str, deque[float]] = {}

    def check(self, key: str, limit: int, window: float) -> float:
        """Record a hit. Return 0 if allowed, else seconds until a slot frees up."""
        now = self._clock()
        hits = self._hits.setdefault(key, deque())
        while hits and hits[0] <= now - window:
            hits.popleft()
        if len(hits) >= limit:
            return max(hits[0] + window - now, 0.001)
        hits.append(now)
        if len(self._hits) > 10_000:  # bound memory: drop idle keys
            self._prune(now, window)
        return 0.0

    def _prune(self, now: float, window: float) -> None:
        for k in [k for k, h in self._hits.items() if not h or h[-1] <= now - window]:
            del self._hits[k]

    def reset(self) -> None:
        self._hits.clear()


limiter = SlidingWindowLimiter()


def rate_limit(bucket: str, limit: int, window_seconds: int):
    """FastAPI dependency: allow `limit` calls per `window_seconds` per user per bucket."""

    async def _dependency(user: CurrentUser = Depends(get_current_user)) -> None:
        if os.getenv('RATE_LIMIT_DISABLED', '').lower() in ('1', 'true', 'yes'):
            return
        retry_after = limiter.check(f'{bucket}:{user.user_id}', limit, window_seconds)
        if retry_after:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f'Too many requests. Try again in {int(retry_after) + 1} seconds.',
                headers={'Retry-After': str(int(retry_after) + 1)},
            )

    return _dependency
