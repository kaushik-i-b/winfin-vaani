"""Append-only, tamper-evident audit chain.

Each event's ``hash`` = SHA-256(prev_hash || canonical JSON of the event body).
Modifying, deleting or re-ordering any stored event breaks verification of every
later event in the same chain (one chain per call session).
"""

from __future__ import annotations

import hashlib
import json
import threading
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from winfin_contracts.events import AuditEvent

GENESIS = "0" * 64
_HASH_EXCLUDE = {"hash", "prev_hash"}


def canonical_body(event: AuditEvent | dict[str, Any]) -> str:
    data = event.model_dump(mode="json") if isinstance(event, AuditEvent) else dict(event)
    body = {k: v for k, v in data.items() if k not in _HASH_EXCLUDE}
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def compute_hash(prev_hash: str, event: AuditEvent | dict[str, Any]) -> str:
    h = hashlib.sha256()
    h.update(prev_hash.encode())
    h.update(canonical_body(event).encode())
    return h.hexdigest()


class AuditChain:
    """Assigns sequence numbers and chain hashes for one session. Thread-safe."""

    def __init__(self, *, last_sequence: int = 0, last_hash: str = GENESIS):
        self._seq = last_sequence
        self._last = last_hash
        self._lock = threading.Lock()

    @property
    def last_hash(self) -> str:
        return self._last

    @property
    def sequence(self) -> int:
        return self._seq

    def seal(self, event: AuditEvent) -> AuditEvent:
        with self._lock:
            self._seq += 1
            event.sequence = self._seq
            event.prev_hash = self._last
            event.hash = compute_hash(self._last, event)
            self._last = event.hash
            return event


@dataclass(slots=True)
class VerificationResult:
    valid: bool
    checked: int
    first_broken_sequence: int | None = None
    reason: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "checked": self.checked,
            "first_broken_sequence": self.first_broken_sequence,
            "reason": self.reason,
        }


def verify_chain(events: Iterable[dict[str, Any] | AuditEvent]) -> VerificationResult:
    prev = GENESIS
    expected_seq = 1
    n = 0
    for ev in events:
        d = ev.model_dump(mode="json") if isinstance(ev, AuditEvent) else dict(ev)
        n += 1
        if d.get("sequence") != expected_seq:
            return VerificationResult(False, n, d.get("sequence"), f"sequence gap: expected {expected_seq}")
        if d.get("prev_hash") != prev:
            return VerificationResult(False, n, d.get("sequence"), "prev_hash does not link to previous event")
        recomputed = compute_hash(prev, d)
        if recomputed != d.get("hash"):
            return VerificationResult(False, n, d.get("sequence"), "content hash mismatch (event modified)")
        prev = d["hash"]
        expected_seq += 1
    return VerificationResult(True, n)
