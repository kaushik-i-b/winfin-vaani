"""Structured JSON logging, Prometheus metrics and OpenTelemetry tracing."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

from prometheus_client import Counter, Gauge, Histogram

CALLS_STARTED = Counter("winfin_calls_started_total", "Calls started", ["mode"])
CALLS_ENDED = Counter("winfin_calls_ended_total", "Calls ended", ["mode", "disposition"])
ACTIVE_CALLS = Gauge("winfin_active_calls", "Active calls", ["mode"])
AUDIT_EVENTS = Counter("winfin_audit_events_total", "Audit events emitted", ["event_type", "simulated"])
PROVIDER_ERRORS = Counter("winfin_provider_errors_total", "Provider errors", ["component", "provider"])
_BUCKETS = (25, 50, 100, 150, 250, 350, 500, 800, 1200, 2000, 3500, 6000)
STAGE_LATENCY = Histogram("winfin_stage_latency_ms", "Measured stage latency (real modes only)", ["stage", "mode"],
                          buckets=_BUCKETS)
WRITER_BATCH_MS = Histogram("winfin_writer_batch_ms", "Persistence writer batch commit time", buckets=_BUCKETS)
WRITER_BATCH_ITEMS = Histogram("winfin_writer_batch_items", "Items per persistence writer batch",
                               buckets=(1, 5, 10, 25, 50, 100, 200, 500, 1000))
BARGE_IN_CANCEL = Histogram("winfin_barge_in_cancel_ms", "Interruption cancellation time", ["mode"],
                            buckets=(1, 2, 5, 10, 25, 50, 100, 150, 250))


class JsonFormatter(logging.Formatter):
    _skip = set(vars(logging.LogRecord("", 0, "", 0, "", (), None))) | {"message", "asctime"}

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for k, v in record.__dict__.items():
            if k not in self._skip and not k.startswith("_"):
                payload[k] = v
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    for noisy in ("uvicorn.access", "httpx", "websockets", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def configure_tracing(app, endpoint: str | None, service_name: str = "winfin-vaani-api") -> bool:  # noqa: ANN001
    """Enable OTLP trace export when OTEL_EXPORTER_OTLP_ENDPOINT is set."""
    if not endpoint:
        return False
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")))
    trace.set_tracer_provider(provider)
    tracer = trace.get_tracer("winfin.api")

    @app.middleware("http")
    async def _trace(request, call_next):  # noqa: ANN001, ANN202
        with tracer.start_as_current_span(f"{request.method} {request.url.path}") as span:
            span.set_attribute("http.method", request.method)
            span.set_attribute("http.route", request.url.path)
            resp = await call_next(request)
            span.set_attribute("http.status_code", resp.status_code)
            return resp

    return True
