"""Temporal worker entrypoint: `python -m winfin_workflows.worker`."""

from __future__ import annotations

import asyncio
import logging

from temporalio.client import Client
from temporalio.worker import Worker

from winfin_api.config import get_settings
from winfin_api.telemetry import configure_logging

from .workflows import PostCallWorkflow, generate_call_report


async def main() -> None:
    s = get_settings()
    configure_logging(s.log_level)
    if not s.temporal_address:
        raise SystemExit("TEMPORAL_ADDRESS is not set; the API runs post-call jobs in-process instead.")
    for attempt in range(30):
        try:
            client = await Client.connect(s.temporal_address, namespace=s.temporal_namespace)
            break
        except Exception as exc:  # Temporal may still be starting under docker compose
            logging.warning("temporal not reachable (%s), retry %d", exc, attempt + 1)
            await asyncio.sleep(3)
    else:
        raise SystemExit("could not connect to Temporal")
    worker = Worker(client, task_queue=s.temporal_task_queue, workflows=[PostCallWorkflow],
                    activities=[generate_call_report])
    logging.info("workflow worker running on queue %s", s.temporal_task_queue)
    await worker.run()


if __name__ == "__main__":
    asyncio.run(main())
