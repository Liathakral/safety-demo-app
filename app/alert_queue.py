"""Alert queue: a tiny interface with a Redis implementation and an in-memory one for tests."""

import json
from collections import deque
from typing import Protocol

import redis

from app.config import Settings


class AlertQueue(Protocol):
    def push(self, payload: dict) -> None: ...

    def pop(self, timeout: int = 1) -> dict | None: ...

    def size(self) -> int: ...


class InMemoryAlertQueue:
    """Single-process queue. Handy for tests and for running the API without Redis."""

    def __init__(self) -> None:
        self._items: deque[dict] = deque()

    def push(self, payload: dict) -> None:
        self._items.append(payload)

    def pop(self, timeout: int = 1) -> dict | None:
        return self._items.popleft() if self._items else None

    def size(self) -> int:
        return len(self._items)


class RedisAlertQueue:
    """FIFO queue on a Redis list: producers LPUSH, the worker blocks on BRPOP."""

    def __init__(self, url: str, key: str) -> None:
        self._client = redis.Redis.from_url(url, decode_responses=True)
        self._key = key

    def push(self, payload: dict) -> None:
        self._client.lpush(self._key, json.dumps(payload))

    def pop(self, timeout: int = 1) -> dict | None:
        item = self._client.brpop([self._key], timeout=timeout)
        return json.loads(item[1]) if item else None

    def size(self) -> int:
        return int(self._client.llen(self._key))


def build_queue(settings: Settings) -> AlertQueue:
    if settings.redis_url:
        return RedisAlertQueue(settings.redis_url, settings.queue_key)
    return InMemoryAlertQueue()
