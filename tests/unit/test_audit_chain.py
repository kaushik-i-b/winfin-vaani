"""Hash-chained, append-only audit trail: sealing and tamper detection."""
from __future__ import annotations

from winfin_audit import GENESIS, AuditChain, verify_chain
from winfin_contracts.events import AuditEvent, AuditEventType


def _events(n: int = 5) -> list[dict]:
    chain = AuditChain()
    out = []
    for i in range(n):
        ev = AuditEvent(call_id="c", tenant_id="t", session_id="s", event_type=AuditEventType.TRANSCRIPT_FINAL,
                        component="stt", data={"i": i, "text": "ನಮಸ್ಕಾರ ₹10,00,000"})
        out.append(chain.seal(ev).model_dump(mode="json"))
    return out


def test_chain_valid() -> None:
    evs = _events()
    assert evs[0]["prev_hash"] == GENESIS
    assert [e["sequence"] for e in evs] == [1, 2, 3, 4, 5]
    assert verify_chain(evs).valid


def test_modified_event_detected() -> None:
    evs = _events()
    evs[2]["data"]["text"] = "tampered"
    res = verify_chain(evs)
    assert not res.valid and res.first_broken_sequence == 3


def test_deleted_event_detected() -> None:
    evs = _events()
    del evs[1]
    assert not verify_chain(evs).valid


def test_reordered_events_detected() -> None:
    evs = _events()
    evs[1], evs[2] = evs[2], evs[1]
    assert not verify_chain(evs).valid


def test_chain_continues_across_restarts() -> None:
    evs = _events(3)
    chain = AuditChain(last_sequence=3, last_hash=evs[-1]["hash"])
    ev = AuditEvent(call_id="c", tenant_id="t", session_id="s", event_type=AuditEventType.REPORT_GENERATED,
                    component="post-call")
    evs.append(chain.seal(ev).model_dump(mode="json"))
    assert verify_chain(evs).valid


def test_every_event_type_has_a_category() -> None:
    for t in AuditEventType:
        ev = AuditEvent(call_id="c", tenant_id="t", session_id="s", event_type=t, component="x")
        assert ev.category
