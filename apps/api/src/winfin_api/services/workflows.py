"""Dispatch post-call work to Temporal when configured; otherwise run in-process.

The in-process path is an explicit, logged deployment choice (TEMPORAL_ADDRESS unset),
not a silent fallback: the health endpoint reports which executor is active, and a
configured-but-unreachable Temporal is reported as degraded.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from ..config import Settings
from ..db import models as m
from .bus import GLOBAL, EventBus
from .reports import generate_and_store

log = logging.getLogger("winfin.workflows")


class WorkflowDispatcher:
    def __init__(self, settings: Settings, factory: async_sessionmaker[AsyncSession], bus: EventBus):
        self.settings = settings
        self.factory = factory
        self.bus = bus
        self.client: Any = None
        self.executor = "in-process"
        self.temporal_error: str | None = None
        self._scheduler: asyncio.Task[None] | None = None

    async def start(self) -> None:
        if self.settings.temporal_address:
            try:
                from temporalio.client import Client

                self.client = await asyncio.wait_for(
                    Client.connect(self.settings.temporal_address, namespace=self.settings.temporal_namespace), 5)
                self.executor = "temporal"
                log.info("workflows: Temporal at %s", self.settings.temporal_address)
            except Exception as exc:
                self.temporal_error = f"{type(exc).__name__}: {exc}"
                self.executor = "in-process (TEMPORAL UNREACHABLE)"
                log.error("workflows: Temporal configured but unreachable (%s); running post-call jobs in-process "
                          "and reporting degraded health", exc)
        else:
            log.info("workflows: TEMPORAL_ADDRESS not set; post-call jobs run in-process")
        self._scheduler = asyncio.create_task(self._callback_scheduler())

    async def stop(self) -> None:
        if self._scheduler:
            self._scheduler.cancel()

    async def post_call(self, call_id: str) -> None:
        if self.client is not None:
            try:
                from winfin_workflows.workflows import POST_CALL_WORKFLOW

                await self.client.start_workflow(POST_CALL_WORKFLOW, call_id, id=f"post-call-{call_id}",
                                                 task_queue=self.settings.temporal_task_queue)
                return
            except Exception as exc:
                log.error("Temporal start_workflow failed for %s (%s); running in-process", call_id, exc)
        async with self.factory() as db:
            report = await generate_and_store(db, call_id)
        await self.bus.publish(call_id, {"type": "report", "call_id": call_id, "summary": report["summary"]})
        await self.bus.publish(GLOBAL, {"type": "report", "call_id": call_id})

    async def _callback_scheduler(self) -> None:
        """Marks due callbacks and notifies operators. It never dials automatically."""
        while True:
            await asyncio.sleep(30)
            try:
                async with self.factory() as db:
                    due = (await db.execute(select(m.Callback).where(
                        m.Callback.status == "scheduled", m.Callback.scheduled_for <= datetime.now(UTC)))).scalars().all()
                    for cb in due:
                        cb.status = "due"
                        await self.bus.publish(GLOBAL, {"type": "callback_due", "callback_id": cb.id,
                                                        "call_id": cb.call_id, "kind": cb.kind})
                    await db.commit()
            except Exception:
                log.exception("callback scheduler iteration failed")
