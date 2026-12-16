# Winfin Vaani backend image (API + media WebSockets; also the Temporal workflow worker).
ARG PYTHON_IMAGE=python:3.12-slim
FROM ${PYTHON_IMAGE} AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
RUN pip install --no-cache-dir "uv>=0.11,<0.12"
WORKDIR /app

# dependencies first (cached layer)
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

COPY packages ./packages
COPY apps/api ./apps/api
COPY apps/voice-worker ./apps/voice-worker
COPY apps/workflow-worker ./apps/workflow-worker
COPY scripts/docker-entrypoint.sh /usr/local/bin/docker-entrypoint.sh
RUN uv sync --frozen --no-dev --no-editable \
 && chmod +x /usr/local/bin/docker-entrypoint.sh \
 && useradd --system --uid 10001 vaani
ENV PATH="/app/.venv/bin:$PATH"
USER vaani
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=40s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health',timeout=4).status==200 else 1)"
ENTRYPOINT ["docker-entrypoint.sh"]
CMD ["api"]
