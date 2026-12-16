"""Temporal workflows. Post-call processing runs here, never on the live audio path."""

from __future__ import annotations

from datetime import timedelta

from temporalio import activity, workflow
from temporalio.common import RetryPolicy

POST_CALL_WORKFLOW = "PostCallWorkflow"


@activity.defn(name="generate_call_report")
async def generate_call_report(call_id: str) -> str:
    from winfin_api.db.session import session_factory
    from winfin_api.services.reports import generate_and_store

    async with session_factory()() as db:
        report = await generate_and_store(db, call_id)
    return report["call"]["disposition"] or "incomplete"


@workflow.defn(name=POST_CALL_WORKFLOW)
class PostCallWorkflow:
    @workflow.run
    async def run(self, call_id: str) -> str:
        return await workflow.execute_activity(
            "generate_call_report", call_id, start_to_close_timeout=timedelta(minutes=2),
            retry_policy=RetryPolicy(maximum_attempts=5, initial_interval=timedelta(seconds=2)),
        )
