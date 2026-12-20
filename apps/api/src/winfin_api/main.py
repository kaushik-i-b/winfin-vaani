"""FastAPI application entrypoint: `uvicorn winfin_api.main:app`."""

from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from winfin_providers.registry import ProviderConfig, ProviderRegistry

from .config import DEFAULT_DEMO_PASSWORD, get_settings
from .db.session import dispose, session_factory
from .deps import AppState
from .routers import auth, calls, data, insights, ws
from .security import RateLimiter
from .services.bus import EventBus
from .services.calls import CallManager
from .services.campaigns import CampaignRunner
from .services.workflows import WorkflowDispatcher
from .services.writer import PersistenceWriter
from .telemetry import configure_logging, configure_tracing

log = logging.getLogger("winfin.api")


def build_registry() -> ProviderRegistry:
    s = get_settings()
    return ProviderRegistry(ProviderConfig(
        stt_provider=s.stt_provider, tts_provider=s.tts_provider, llm_provider=s.llm_provider,
        telephony_provider=s.telephony_provider, vad_provider=s.vad_provider, sarvam_api_key=s.sarvam_api_key,
        sarvam_stt_model=s.sarvam_stt_model, sarvam_tts_model=s.sarvam_tts_model,
        assemblyai_api_key=s.assemblyai_api_key, openai_api_key=s.openai_api_key, openai_model=s.openai_model,
        openai_base_url=s.openai_base_url, gemini_api_key=s.gemini_api_key, gemini_model=s.gemini_model,
        exotel_account_sid=s.exotel_account_sid, exotel_api_key=s.exotel_api_key, exotel_api_token=s.exotel_api_token,
        exotel_caller_id=s.exotel_caller_id, exotel_region=s.exotel_region, exotel_api_base_url=s.exotel_api_base_url,
    ))


@asynccontextmanager
async def lifespan(app: FastAPI):  # noqa: ANN201
    s = get_settings()
    configure_logging(s.log_level)
    if s.is_production and s.jwt_secret.startswith("dev-only"):
        raise RuntimeError("JWT_SECRET must be set in production")
    if s.is_production and s.seed_demo_data and s.demo_password == DEFAULT_DEMO_PASSWORD:
        raise RuntimeError("DEMO_PASSWORD must be changed from the default in production (or set SEED_DEMO_DATA=false)")
    factory = session_factory()
    if s.seed_demo_data:
        from .seed import seed

        try:
            async with factory() as db:
                await seed(db)
        except Exception:
            log.exception("seeding failed (are migrations applied? run `alembic upgrade head`)")
    bus = EventBus(s.redis_url)
    await bus.start()
    writer = PersistenceWriter(factory)
    await writer.start()
    registry = build_registry()
    workflows = WorkflowDispatcher(s, factory, bus)
    await workflows.start()
    manager = CallManager(s, registry, bus, writer, factory, post_call=workflows.post_call)
    app.state.winfin = AppState(settings=s, registry=registry, bus=bus, writer=writer, manager=manager,
                                workflows=workflows, campaigns=CampaignRunner(manager), factory=factory)
    log.info("Winfin Vaani API ready", extra={"mode": s.app_mode, "real_calls": s.enable_real_calls})
    yield
    for live in list(manager.calls.values()):
        if not live.finalized:
            if live.task:
                live.task.cancel()
            if live.pipeline:
                await live.pipeline.stop("server_shutdown")
            await manager.finalize(live, reason="server_shutdown")
    await workflows.stop()
    await writer.stop()
    await bus.stop()
    await dispose()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Winfin Vaani API", version="0.1.0", lifespan=lifespan,
                  docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in s.cors_origins.split(",") if o.strip()],
                       allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    limiter = RateLimiter(s.rate_limit_per_minute)

    @app.middleware("http")
    async def rate_limit_and_log(request: Request, call_next):  # noqa: ANN001, ANN202
        path = request.url.path
        if path.startswith("/api/") and not path.startswith("/api/webhooks"):
            key = request.headers.get("authorization", "")[-24:] or (request.client.host if request.client else "?")
            if not limiter.allow(key):
                return JSONResponse({"detail": "rate limit exceeded"}, status_code=429)
        t0 = time.perf_counter()
        response = await call_next(request)
        if path.startswith("/api/") and not path.startswith("/api/health"):
            log.info("http", extra={"method": request.method, "path": path, "status": response.status_code,
                                    "ms": round((time.perf_counter() - t0) * 1000, 1)})
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    for r in (auth.router, calls.router, data.router, insights.router, ws.router):
        app.include_router(r)

    @app.get("/api/health")
    async def health(request: Request) -> JSONResponse:
        st = request.app.state.winfin
        checks: dict[str, object] = {}
        ok = True
        try:
            async with st.factory() as db:
                await db.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception as exc:
            checks["database"] = f"error: {type(exc).__name__}"
            ok = False
        checks["redis"] = "ok" if st.bus.redis_connected else ("not_configured" if not s.redis_url else "unreachable")
        checks["workflows"] = st.workflows.executor
        checks["writer_queue"] = st.writer.queue.qsize()
        checks["writer_pending"] = st.writer.pending()
        checks["writer_dropped"] = st.writer.dropped
        checks["active_calls"] = sum(1 for c in st.manager.calls.values() if not c.finalized)
        degraded = (s.redis_url and not st.bus.redis_connected) or st.workflows.temporal_error
        return JSONResponse({"status": "ok" if ok and not degraded else ("degraded" if ok else "error"),
                             "mode": s.app_mode, "checks": checks}, status_code=200 if ok else 503)

    @app.get("/metrics", include_in_schema=False)
    async def metrics() -> PlainTextResponse:
        return PlainTextResponse(generate_latest().decode(), media_type=CONTENT_TYPE_LATEST)

    configure_tracing(app, s.otel_exporter_otlp_endpoint)
    return app


app = create_app()
