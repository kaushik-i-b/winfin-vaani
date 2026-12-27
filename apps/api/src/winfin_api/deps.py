"""Shared request dependencies: application state, authentication, authorisation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

import jwt
from fastapi import Depends, HTTPException, Request, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .security import Principal, decode_token

if TYPE_CHECKING:
    from winfin_providers.registry import ProviderRegistry

    from .config import Settings
    from .services.bus import EventBus
    from .services.calls import CallManager
    from .services.campaigns import CampaignRunner
    from .services.workflows import WorkflowDispatcher
    from .services.writer import PersistenceWriter


@dataclass
class AppState:
    settings: Settings
    registry: ProviderRegistry
    bus: EventBus
    writer: PersistenceWriter
    manager: CallManager
    workflows: WorkflowDispatcher
    campaigns: CampaignRunner
    factory: Any


def get_state(request: Request) -> AppState:
    return request.app.state.winfin


_bearer = HTTPBearer(auto_error=False)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> Principal:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "authentication required")
    try:
        return decode_token(creds.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or expired token") from exc


def require(*perms: str):  # noqa: ANN201
    def dep(user: Principal = Depends(current_user)) -> Principal:
        missing = [p for p in perms if not user.can(p)]
        if missing:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"missing permission: {', '.join(missing)}")
        return user

    return dep


def ws_user(ws: WebSocket) -> Principal | None:
    token = ws.query_params.get("token")
    if not token:
        return None
    try:
        return decode_token(token)
    except jwt.PyJWTError:
        return None
