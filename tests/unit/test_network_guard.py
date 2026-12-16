"""The test suite itself must be unable to reach real providers (no paid calls, no real API usage)."""
from __future__ import annotations

import os
import socket

import pytest


def test_external_connect_is_blocked() -> None:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(RuntimeError, match="blocked"):
            s.connect(("1.1.1.1", 443))
    finally:
        s.close()


def test_proxy_variables_cleared() -> None:
    assert not any(os.environ.get(v) for v in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"))
