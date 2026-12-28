"""Typed, reviewable plans for a project task. No external actions are executed."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import get_db
from .models import Organization, Workspace, TaskEvent
from .rooms import current_room
from .schemas import StrictModel, EventCreate
from .security import require_writer, require_admin
from .service import get_task, append_event, calculate_hash

router = APIRouter(tags=["governed plans"])


class Step(StrictModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,31}$")
    action: str = Field(min_length=1, max_length=500, pattern=r"\S")
    acceptance: str = Field(min_length=1, max_length=500, pattern=r"\S")
    depends_on: list[str] = Field(default_factory=list, max_length=16)


class Plan(StrictModel):
    goal: str = Field(min_length=1, max_length=1000, pattern=r"\S")
    steps: list[Step] = Field(min_length=1, max_length=16)
    risks: list[str] = Field(default_factory=list, max_length=10)
    assumptions: list[str] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def validate_order(self):
        seen = set()
        for step in self.steps:
            if step.id in seen or not set(step.depends_on) <= seen:
                raise ValueError("Step IDs must be unique and dependencies must precede their step")
            seen.add(step.id)
        if any(not text.strip() or len(text) > 500 for text in self.risks + self.assumptions):
            raise ValueError("Risk and assumption entries must contain 1–500 characters")
        return self


class Approval(StrictModel):
    plan_hash: str = Field(pattern=r"^[a-f0-9]{64}$")


def write(db, room, task_id, data):
    task = get_task(db, room.tenant_id, task_id)
    if task is None:
        raise HTTPException(404, "Task not found")
    try:
        event, _ = append_event(db, room.tenant_id, task, data, governed=True)
        db.commit()
        return {"task_id": task_id, "sequence": event.sequence, **event.payload}
    except (ValueError, IntegrityError) as exc:
        db.rollback()
        raise HTTPException(409, "Plan conflicts with current task state") from exc


@router.post("/v1/room/plans/{task_id}", dependencies=[Depends(require_writer)])
def propose(
    task_id: str, plan: Plan, room: Workspace = Depends(current_room), db: Session = Depends(get_db)
):
    material = plan.model_dump(mode="json")
    digest = calculate_hash(material)
    return write(
        db,
        room,
        task_id,
        EventCreate(
            event_type="plan.proposed",
            actor_type="system",
            actor_id="iq-plan-api",
            payload={"plan": material, "plan_hash": digest},
            idempotency_key=f"plan:{task_id}:{digest}",
        ),
    )


@router.get("/v1/room/plans/{task_id}")
def get_plan(task_id: str, room: Workspace = Depends(current_room), db: Session = Depends(get_db)):
    if get_task(db, room.tenant_id, task_id) is None:
        raise HTTPException(404, "Task not found")
    events = db.scalars(
        select(TaskEvent)
        .where(
            TaskEvent.tenant_id == room.tenant_id,
            TaskEvent.task_id == task_id,
            TaskEvent.event_type.in_(["plan.proposed", "plan.approved"]),
        )
        .order_by(TaskEvent.sequence)
    ).all()
    if not events:
        raise HTTPException(404, "Plan not found")
    return {
        **events[0].payload,
        "approved": len(events) == 2,
        "approval_sequence": events[1].sequence if len(events) == 2 else None,
    }


@router.post("/v1/admin/workspaces/{room_id}/plans/{task_id}/approve")
def approve(
    room_id: str,
    task_id: str,
    body: Approval,
    tenant: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    room = db.scalar(
        select(Workspace)
        .join(Organization)
        .where(
            Organization.tenant_id == tenant,
            Workspace.id == room_id,
            Workspace.project_goal.is_not(None),
        )
    )
    if room is None:
        raise HTTPException(404, "Project room not found")
    return write(
        db,
        room,
        task_id,
        EventCreate(
            event_type="plan.approved",
            actor_type="system",
            actor_id="iq-workspace-admin",
            payload={"plan_hash": body.plan_hash},
            idempotency_key=f"approve:{task_id}:{body.plan_hash}",
        ),
    )
