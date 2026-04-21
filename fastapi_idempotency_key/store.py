from __future__ import annotations

import time
from abc import ABC, abstractmethod
from typing import Optional

from .models import IdempotencyRecord


class IdempotencyStore(ABC):
    @abstractmethod
    async def get(self, key: str) -> Optional[IdempotencyRecord]:
        ...

    @abstractmethod
    async def set(self, record: IdempotencyRecord) -> None:
        ...


class MemoryIdempotencyStore(IdempotencyStore):
    """
    In-process store for development and testing.
    Use a Redis-backed store in production for multi-instance deployments.
    """

    def __init__(self) -> None:
        self._store: dict[str, IdempotencyRecord] = {}

    async def get(self, key: str) -> Optional[IdempotencyRecord]:
        record = self._store.get(key)
        if record and time.time() > record.expires_at:
            del self._store[key]
            return None
        return record

    async def set(self, record: IdempotencyRecord) -> None:
        self._store[record.key] = record

    def _size(self) -> int:
        return len(self._store)
