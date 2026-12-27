"""Live event fan-out to WebSocket subscribers; optional Redis relay across instances."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import uuid
from collections import defaultdict
from typing import Any

log = logging.getLogger("winfin.bus")

GLOBAL = "*"


class EventBus:
    def __init__(self, redis_url: str | None = None, queue_size: int = 2000):
        self._subs: dict[str, set[asyncio.Queue[dict[str, Any]]]] = defaultdict(set)
        self._queue_size = queue_size
        self._redis_url = redis_url
        self._redis = None
        self._instance = str(uuid.uuid4())
        self._relay_task: asyncio.Task[None] | None = None
        self.dropped = 0

    async def start(self) -> None:
        if not self._redis_url:
            return
        try:
            import redis.asyncio as aioredis

            self._redis = aioredis.from_url(self._redis_url, decode_responses=True)
            await self._redis.ping()
            self._relay_task = asyncio.create_task(self._relay())
            log.info("event bus: redis relay enabled")
        except Exception as exc:  # Redis is optional for single-instance deployments
            log.warning("event bus: redis unavailable (%s); using in-process fan-out only", exc)
            self._redis = None

    async def stop(self) -> None:
        if self._relay_task:
            self._relay_task.cancel()
        if self._redis is not None:
            with contextlib.suppress(Exception):
                await self._redis.aclose()

    @property
    def redis_connected(self) -> bool:
        return self._redis is not None

    def subscribe(self, channel: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=self._queue_size)
        self._subs[channel].add(q)
        return q

    def unsubscribe(self, channel: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subs[channel].discard(q)

    def _deliver(self, channel: str, message: dict[str, Any]) -> None:
        for ch in (channel, GLOBAL):
            for q in list(self._subs.get(ch, ())):
                if q.full():
                    with contextlib.suppress(asyncio.QueueEmpty):
                        q.get_nowait()
                    self.dropped += 1
                q.put_nowait(message)

    async def publish(self, channel: str, message: dict[str, Any]) -> None:
        self._deliver(channel, message)
        if self._redis is not None:
            try:
                await self._redis.publish("winfin:events", json.dumps(
                    {"origin": self._instance, "channel": channel, "message": message}, default=str))
            except Exception as exc:
                log.debug("redis publish failed: %s", exc)

    async def _relay(self) -> None:
        assert self._redis is not None
        pubsub = self._redis.pubsub()
        await pubsub.subscribe("winfin:events")
        async for item in pubsub.listen():
            if item.get("type") != "message":
                continue
            try:
                env = json.loads(item["data"])
            except (TypeError, json.JSONDecodeError):
                continue
            if env.get("origin") != self._instance:
                self._deliver(env["channel"], env["message"])
