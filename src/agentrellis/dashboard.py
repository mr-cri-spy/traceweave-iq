from __future__ import annotations

from datetime import timezone
from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from .db import get_db
from .models import Task, TaskEvent
from .security import require_tenant

router = APIRouter(tags=["dashboard"])


@router.get("/v1/dashboard/summary")
def dashboard_summary(
    limit: int = Query(default=50, ge=1, le=100),
    tenant_id: str = Depends(require_tenant),
    db: Session = Depends(get_db),
):
    """Return bounded operational metrics for the authenticated tenant only."""
    tasks = db.scalars(
        select(Task).where(Task.tenant_id == tenant_id)
        .order_by(Task.updated_at.desc()).limit(limit)
    ).all()
    total_tasks = db.scalar(select(func.count(Task.id)).where(Task.tenant_id == tenant_id)) or 0
    status_rows = db.execute(
        select(Task.status, func.count(Task.id)).where(Task.tenant_id == tenant_id)
        .group_by(Task.status)
    ).all()
    event_count = db.scalar(select(func.count(TaskEvent.id)).where(TaskEvent.tenant_id == tenant_id)) or 0
    events = db.execute(
        select(TaskEvent, Task.title).join(Task, Task.id == TaskEvent.task_id)
        .where(TaskEvent.tenant_id == tenant_id)
        .order_by(TaskEvent.occurred_at.desc()).limit(limit)
    ).all()
    # Aggregate all tenant events; the recent activity limit only controls displayed rows.
    outcome_rows = db.execute(
        select(TaskEvent.event_type, func.count(TaskEvent.id))
        .where(
            TaskEvent.tenant_id == tenant_id,
            TaskEvent.event_type.in_(
                ("outcome.reported", "outcome.verified", "tool.failed", "task.failed")
            ),
        )
        .group_by(TaskEvent.event_type)
    ).all()
    outcome_totals = {event_type: count for event_type, count in outcome_rows}
    actors = db.execute(
        select(TaskEvent.actor_type, TaskEvent.actor_id).where(TaskEvent.tenant_id == tenant_id)
        .distinct()
    ).all()
    return {
        "tenant_id": tenant_id,
        "generated_at": __import__("datetime").datetime.now(timezone.utc).isoformat(),
        "task_count": total_tasks,
        "event_count": event_count,
        "agent_count": len({(kind, actor) for kind, actor in actors if kind == "agent"}),
        "status_breakdown": {status: count for status, count in status_rows},
        "outcome_counts": {
            "reported": outcome_totals.get("outcome.reported", 0),
            "verified": outcome_totals.get("outcome.verified", 0),
            "failed": outcome_totals.get("tool.failed", 0) + outcome_totals.get("task.failed", 0),
        },
        "tasks": [{
            "id": task.id, "title": task.title, "status": task.status,
            "created_at": task.created_at.isoformat(), "updated_at": task.updated_at.isoformat(),
        } for task in tasks],
        "activity": [{
            "id": event.id, "task_id": event.task_id, "task_title": title,
            "sequence": event.sequence, "event_type": event.event_type,
            "actor_type": event.actor_type, "actor_id": event.actor_id,
            "occurred_at": event.occurred_at.isoformat(),
        } for event, title in events],
    }


@router.get("/dashboard", response_class=HTMLResponse, include_in_schema=False)
def dashboard_page():
    from importlib.resources import files
    from secrets import token_urlsafe

    nonce = token_urlsafe(24)
    page = files("agentrellis").joinpath("dashboard.html").read_text(encoding="utf-8")
    return HTMLResponse(page.replace("__NONCE__", nonce), headers={
        "Cache-Control": "no-store",
        "Referrer-Policy": "no-referrer",
        "Content-Security-Policy": (
            f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'nonce-{nonce}'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
        ),
    })
