from __future__ import annotations

import hashlib
import json
import uuid
from datetime import datetime, timezone
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from .models import Task, TaskEvent, Workspace
from .schemas import EventCreate


GENESIS_HASH = "0" * 64
TERMINAL = {"completed", "failed", "cancelled"}


def canonical_json(value: dict) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=str)


def calculate_hash(event_data: dict) -> str:
    return hashlib.sha256(canonical_json(event_data).encode("utf-8")).hexdigest()


def _utc_iso(value: datetime) -> str:
    # SQLite does not preserve timezone metadata in DATETIME columns.
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _idempotency_fingerprint(data: EventCreate) -> str:
    # When occurred_at is omitted, retries should remain idempotent despite server time.
    material = {
        "schema_version": data.schema_version,
        "event_type": data.event_type,
        "actor_type": data.actor_type,
        "actor_id": data.actor_id,
        "occurred_at": _utc_iso(data.occurred_at) if data.occurred_at else None,
        "payload": data.payload,
        "evidence": [item.model_dump(mode="json") for item in data.evidence],
    }
    return calculate_hash(material)


def create_task(db: Session, tenant_id: str, title: str, description: str | None) -> Task:
    task = Task(tenant_id=tenant_id, title=title, description=description, status="pending")
    db.add(task)
    db.flush()
    append_event(
        db, tenant_id, task,
        EventCreate(
            event_type="task.created",
            actor_type="system",
            actor_id="agentrellis-api",
            payload={"reason": "task_created"},
        ),
    )
    db.commit()
    db.refresh(task)
    return task


def get_task(db: Session, tenant_id: str, task_id: str) -> Task | None:
    return db.scalar(select(Task).where(Task.id == task_id, Task.tenant_id == tenant_id))


def append_event(db: Session, tenant_id: str, task: Task, data: EventCreate, *, governed: bool = False) -> tuple[TaskEvent, bool]:
    # Serialize writers for this task on databases that support row locks.
    # This keeps sequence allocation and previous-hash selection in one order.
    locked_task = db.scalar(
        select(Task).where(Task.id == task.id, Task.tenant_id == tenant_id).with_for_update().execution_options(populate_existing=True)
    )
    if locked_task is None:
        raise ValueError("Task not found")

    task = locked_task
    if data.event_type in {"plan.proposed", "plan.approved"} and not governed:
        raise ValueError("Use the dedicated plan endpoints")
    if data.event_type == "memory.recorded" and db.scalar(
        select(Workspace.id).where(Workspace.tenant_id == tenant_id, Workspace.project_goal.is_not(None))
    ) is None:
        raise ValueError("Memory requires a dedicated project room")
    fingerprint = _idempotency_fingerprint(data)
    if data.idempotency_key:
        existing = db.scalar(select(TaskEvent).where(
            TaskEvent.tenant_id == tenant_id,
            TaskEvent.idempotency_key == data.idempotency_key,
        ))
        if existing:
            if existing.task_id != task.id or existing.idempotency_fingerprint != fingerprint:
                raise ValueError("Idempotency key was already used for a different request")
            return existing, True

    if task.status in TERMINAL:
        raise ValueError(f"Task is already {task.status}; terminal tasks cannot accept new events")

    sequence = db.scalar(select(func.max(TaskEvent.sequence)).where(TaskEvent.task_id == task.id)) or 0
    proposal = db.scalar(select(TaskEvent).where(
        TaskEvent.task_id == task.id, TaskEvent.event_type == "plan.proposed"
    ))
    approval = db.scalar(select(TaskEvent).where(
        TaskEvent.task_id == task.id, TaskEvent.event_type == "plan.approved"
    ))
    if data.event_type == "plan.proposed":
        if task.status != "pending" or proposal is not None:
            raise ValueError("Plan requires a new pending task")
        if sequence != 1:
            raise ValueError("Plan must precede all other task activity")
    elif data.event_type == "plan.approved":
        if proposal is None or approval is not None or data.payload.get("plan_hash") != proposal.payload["plan_hash"]:
            raise ValueError("No pending plan matches the supplied hash")
    elif proposal is not None and approval is None:
        if data.event_type not in {"task.cancelled", "task.failed"}:
            raise ValueError("Plan approval required before work can be recorded")

    previous = db.scalar(select(TaskEvent.event_hash).where(
        TaskEvent.task_id == task.id
    ).order_by(TaskEvent.sequence.desc()).limit(1)) or GENESIS_HASH

    next_status = transition(task.status, data.event_type)

    event_id = str(uuid.uuid4())
    occurred_at = (data.occurred_at or datetime.now(timezone.utc)).astimezone(timezone.utc)
    core = {
        "id": event_id,
        "tenant_id": tenant_id,
        "task_id": task.id,
        "sequence": sequence + 1,
        "schema_version": data.schema_version,
        "event_type": data.event_type,
        "actor_type": data.actor_type,
        "actor_id": data.actor_id,
        "occurred_at": _utc_iso(occurred_at),
        "payload": data.payload,
        "evidence": [item.model_dump(mode="json") for item in data.evidence],
        "previous_hash": previous,
        "idempotency_key": data.idempotency_key,
        "idempotency_fingerprint": fingerprint if data.idempotency_key else None,
    }
    event_hash = calculate_hash(core)
    event = TaskEvent(
        id=event_id, tenant_id=tenant_id, task_id=task.id, sequence=sequence + 1,
        schema_version=data.schema_version, event_type=data.event_type,
        actor_type=data.actor_type, actor_id=data.actor_id,
        occurred_at=occurred_at, payload=data.payload,
        evidence=[item.model_dump(mode="json") for item in data.evidence],
        idempotency_key=data.idempotency_key,
        idempotency_fingerprint=fingerprint if data.idempotency_key else None,
        previous_hash=previous, event_hash=event_hash,
    )
    task.status = next_status
    task.updated_at = datetime.now(timezone.utc)
    db.add(event)
    db.flush()
    return event, False


def verify_task_chain(db: Session, tenant_id: str, task_id: str) -> dict:
    events = db.scalars(select(TaskEvent).where(
        TaskEvent.tenant_id == tenant_id,
        TaskEvent.task_id == task_id,
    ).order_by(TaskEvent.sequence.asc())).all()
    previous = GENESIS_HASH
    for expected_sequence, event in enumerate(events, start=1):
        core = {
            "id": event.id,
            "tenant_id": event.tenant_id,
            "task_id": event.task_id,
            "sequence": event.sequence,
            "schema_version": event.schema_version,
            "event_type": event.event_type,
            "actor_type": event.actor_type,
            "actor_id": event.actor_id,
            "occurred_at": _utc_iso(event.occurred_at),
            "payload": event.payload,
            "evidence": event.evidence,
            "previous_hash": event.previous_hash,
            "idempotency_key": event.idempotency_key,
            "idempotency_fingerprint": event.idempotency_fingerprint,
        }
        if event.sequence != expected_sequence or event.previous_hash != previous or calculate_hash(core) != event.event_hash:
            return {
                "valid": False, "event_count": len(events),
                "checked_through_sequence": expected_sequence - 1,
                "first_invalid_sequence": expected_sequence,
                "message": "Hash chain verification failed",
            }
        previous = event.event_hash
    return {
        "valid": True, "event_count": len(events),
        "checked_through_sequence": len(events),
        "first_invalid_sequence": None,
        "message": "All event hashes and sequence links are valid",
    }


def transition(status: str, event_type: str) -> str:
    next_status = status
    if event_type in {"agent.started", "tool.started"}:
        next_status = "running"
    elif event_type in {"approval.requested", "plan.proposed"}:
        next_status = "waiting_approval"
    elif event_type in {"plan.approved", "approval.granted", "tool.succeeded", "artifact.created", "agent.handoff"}:
        next_status = "running"
    elif event_type == "outcome.verified":
        next_status = "completed"
    elif event_type == "task.failed":
        next_status = "failed"
    elif event_type == "task.cancelled":
        next_status = "cancelled"
    return next_status
