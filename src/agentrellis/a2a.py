"""Conservative A2A task-update adapter for AgenTrellis.

The HTTP integration accepts A2A Task snapshots and TaskStatusUpdateEvent-like
objects after the caller has correlated the remote task to a local AgenTrellis
task. It intentionally does not implement the full A2A JSON-RPC transport.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from typing import Any

from .schemas import EventCreate

_STATE_TO_EVENT = {
    "submitted": "agent.started",
    "working": "agent.started",
    "input-required": "approval.requested",
    "auth-required": "approval.requested",
    "completed": "outcome.reported",
    "failed": "task.failed",
    "rejected": "task.failed",
    "canceled": "task.cancelled",
    "cancelled": "task.cancelled",
}


def translate_a2a_task_update(
    update: dict[str, Any],
    *,
    actor_id: str = "a2a-peer",
) -> EventCreate:
    """Translate one A2A task update into an idempotent ledger event.

    Accepts either a Task-like object with ``id`` or a TaskStatusUpdateEvent
    with ``taskId``. Remote completion is only ``outcome.reported``; only the
    independent AgenTrellis verifier credential may append verified outcomes.
    Message/part/artifact contents are deliberately not copied into payloads.
    """
    if not isinstance(update, dict):
        raise ValueError("A2A task update must be an object")
    if not isinstance(actor_id, str) or not actor_id or len(actor_id) > 200:
        raise ValueError("actor_id must be a non-empty string up to 200 chars")

    status_data = update.get("status")
    if not isinstance(status_data, dict):
        raise ValueError("A2A task update requires a status object")
    state = status_data.get("state")
    if not isinstance(state, str) or state not in _STATE_TO_EVENT:
        raise ValueError(f"Unsupported or unmapped A2A task state: {state}")

    external_task_id = update.get("id", update.get("taskId"))
    if not isinstance(external_task_id, str) or not external_task_id or len(external_task_id) > 512:
        raise ValueError("A2A task update requires a non-empty task id up to 512 chars")
    context_id = update.get("contextId")
    if context_id is not None and (not isinstance(context_id, str) or len(context_id) > 512):
        raise ValueError("A2A contextId must be a string up to 512 chars")

    # A2A status timestamps distinguish repeated visits to the same state while
    # keeping webhook retries of the same update idempotent.
    status_timestamp = status_data.get("timestamp")
    occurred_at = None
    timestamp_key = None
    if status_timestamp is not None:
        if not isinstance(status_timestamp, str) or not status_timestamp:
            raise ValueError("A2A status timestamp must be a non-empty RFC 3339 string")
        try:
            occurred_at = datetime.fromisoformat(status_timestamp.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("A2A status timestamp must be a valid RFC 3339 timestamp") from exc
        if occurred_at.tzinfo is None:
            raise ValueError("A2A status timestamp must include a timezone")
        occurred_at = occurred_at.astimezone(timezone.utc)
        timestamp_key = occurred_at.isoformat()

    # Without a status timestamp, retain state-based retry deduplication.
    key_material = json.dumps(
        [external_task_id, context_id, state, timestamp_key],
        separators=(",", ":"), ensure_ascii=False
    )
    idempotency_key = "a2a:" + hashlib.sha256(key_material.encode("utf-8")).hexdigest()

    return EventCreate(
        event_type=_STATE_TO_EVENT[state],
        actor_type="agent",
        actor_id=actor_id,
        occurred_at=occurred_at,
        payload={
            "protocol": "a2a",
            "a2a_task_id": external_task_id,
            "a2a_context_id": context_id,
            "a2a_state": state,
        },
        idempotency_key=idempotency_key,
    )
