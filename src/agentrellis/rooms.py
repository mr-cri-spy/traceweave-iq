"""One dedicated workspace per project. The key selects the room."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from .connectors import Delivery
from .db import get_db
from .models import Task, TaskEvent, Workspace
from .security import require_tenant, require_writer

router = APIRouter(prefix="/v1/room", tags=["project rooms"])


def current_room(tenant: str = Depends(require_tenant), db: Session = Depends(get_db)):
    room = db.scalar(
        select(Workspace).where(Workspace.tenant_id == tenant, Workspace.project_goal.is_not(None))
    )
    if room is None:
        raise HTTPException(404, "Project room not found")
    return room


@router.get("")
def overview(
    room: Workspace = Depends(current_room),
    db: Session = Depends(get_db),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    tasks = db.scalars(
        select(Task)
        .where(Task.tenant_id == room.tenant_id)
        .order_by(Task.created_at.desc(), Task.id)
        .offset(offset)
        .limit(limit)
    )
    return {
        "id": room.id,
        "name": room.name,
        "goal": room.project_goal,
        "tasks": [{"id": t.id, "title": t.title, "status": t.status} for t in tasks],
    }


@router.get("/memory")
def recall(
    room: Workspace = Depends(current_room),
    db: Session = Depends(get_db),
    topic: str | None = Query(None, max_length=120),
    limit: int = Query(25, ge=1, le=100),
    offset: int = Query(0, ge=0),
):
    query = select(TaskEvent).where(
        TaskEvent.tenant_id == room.tenant_id, TaskEvent.event_type == "memory.recorded"
    )
    if topic is not None:
        query = query.where(TaskEvent.payload["topic"].as_string() == topic)
    notes = db.scalars(
        query.order_by(TaskEvent.created_at.desc(), TaskEvent.id).offset(offset).limit(limit)
    )
    return {
        "room_id": room.id,
        "schema": "iq.memory.v1",
        "notes": [
            {
                "source_task": e.task_id,
                "sequence": e.sequence,
                "author": e.actor_id,
                "recorded_at": e.created_at,
                "note": e.payload,
                "event_hash": e.event_hash,
            }
            for e in notes
        ],
    }


def recent_streams(room, db):
    """Reject oversized samples instead of scoring partial task histories."""
    ids = (
        select(Task.id)
        .where(Task.tenant_id == room.tenant_id)
        .order_by(Task.updated_at.desc(), Task.id)
        .limit(100)
    )
    events = db.scalars(
        select(TaskEvent)
        .where(TaskEvent.tenant_id == room.tenant_id, TaskEvent.task_id.in_(ids))
        .order_by(TaskEvent.task_id, TaskEvent.sequence)
        .limit(5001)
    )
    groups = {}
    for i, event in enumerate(events):
        if i >= 5000:
            raise HTTPException(422, "Room analysis exceeds 5000 events")
        groups.setdefault(event.task_id, []).append(event)
    return list(groups.values())


@router.get("/scores")
def scorecard(room: Workspace = Depends(current_room), db: Session = Depends(get_db)):
    from .insights import scores

    streams = recent_streams(room, db)
    return {"tasks_sampled": len(streams), "agents": scores(streams)}


@router.get("/warnings")
def warnings(
    topic: str = Query(min_length=1, max_length=120),
    room: Workspace = Depends(current_room),
    db: Session = Depends(get_db),
):
    from .insights import warnings_for

    return warnings_for(recent_streams(room, db), topic)


@router.get("/conflicts")
def check_conflicts(
    topic: str = Query(min_length=1, max_length=120),
    room: Workspace = Depends(current_room),
    db: Session = Depends(get_db),
):
    from .insights import conflicts

    return conflicts(recent_streams(room, db), topic)


@router.get("/replay/{task_id}")
def replay(
    task_id: str,
    through: int | None = Query(None, ge=1),
    room: Workspace = Depends(current_room),
    db: Session = Depends(get_db),
):
    from .service import get_task, transition, verify_task_chain

    if get_task(db, room.tenant_id, task_id) is None:
        raise HTTPException(404, "Task not found")
    integrity = verify_task_chain(db, room.tenant_id, task_id)
    if not integrity["valid"] or not integrity["event_count"]:
        raise HTTPException(409, "Cannot replay invalid history")
    end = through or integrity["event_count"]
    if end > integrity["event_count"]:
        raise HTTPException(422, "Sequence beyond task history")
    events = db.scalars(
        select(TaskEvent)
        .where(
            TaskEvent.tenant_id == room.tenant_id,
            TaskEvent.task_id == task_id,
            TaskEvent.sequence <= end,
        )
        .order_by(TaskEvent.sequence)
    )
    status = "pending"
    timeline = []
    for event in events:
        status = transition(status, event.event_type)
        timeline.append(
            {
                "sequence": event.sequence,
                "actor": event.actor_id,
                "event": event.event_type,
                "status": status,
                "evidence_count": len(event.evidence),
            }
        )
    return {"task_id": task_id, "through": end, "status": status, "timeline": timeline}


@router.get("/route")
def route(
    skill: str = Query(min_length=1, max_length=120),
    room: Workspace = Depends(current_room),
    db: Session = Depends(get_db),
):
    """Rank by smoothed verification rate, withholding thin or unsuccessful samples."""
    from .insights import scores

    rows = scores(recent_streams(room, db), skill)
    candidates = [row for row in rows if row["resolved"] >= 3 and row["verified"] > 0]
    candidates.sort(
        key=lambda row: (
            -(row["verified"] + 1) / (row["resolved"] + 2),
            -row["resolved"],
            row["agent"],
        )
    )
    return {
        "recommendation": candidates[0]["agent"] if candidates else None,
        "candidates": candidates,
        "minimum_resolved": 3,
    }


@router.get("/connectors")
def directory(room: Workspace = Depends(current_room)):
    from .connectors import BUILTINS, catalog

    return BUILTINS + [
        dict(**m.model_dump(), endpoint=f"/v1/room/connectors/{m.slug}/{{task_id}}")
        for m in catalog().values()
    ]


@router.post("/connectors/{slug}/{task_id}", dependencies=[Depends(require_writer)])
def deliver(
    slug: str,
    task_id: str,
    delivery: Delivery,
    room: Workspace = Depends(current_room),
    db: Session = Depends(get_db),
):
    from sqlalchemy.exc import IntegrityError
    from .connectors import translate
    from .service import get_task, append_event

    task = get_task(db, room.tenant_id, task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    try:
        event, reused = append_event(db, room.tenant_id, task, translate(slug, delivery))
        db.commit()
        return {"id": event.id, "event_type": event.event_type, "duplicate": reused}
    except (ValueError, IntegrityError) as exc:
        db.rollback()
        raise HTTPException(409, "Delivery conflict") from exc
