#!/bin/sh
# Container entrypoint. Roles: api (default), migrate, workflow-worker.
set -e
cd /app/apps/api
case "${1:-api}" in
  migrate)
    exec alembic upgrade head ;;
  api|voice-worker)
    # Media WebSockets (/ws/voice, /ws/exotel) are served by the same process as the REST API in this
    # MVP: live call state is in-process, so media must reach the process that created the call.
    if [ "${RUN_MIGRATIONS:-true}" = "true" ]; then alembic upgrade head; fi
    exec uvicorn winfin_api.main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers \
      --forwarded-allow-ips="${FORWARDED_ALLOW_IPS:-127.0.0.1}" --ws-ping-interval 20 --ws-ping-timeout 20 ;;
  workflow-worker)
    exec python -m winfin_workflows.worker ;;
  *)
    exec "$@" ;;
esac
