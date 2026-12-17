from __future__ import annotations

import csv
import io
import json
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import get_db
from .models import AuditRecord, Organization, Workspace, Task, TaskEvent
from .security import require_admin
from .service import verify_task_chain

router = APIRouter(prefix="/v1/admin/audit", tags=["audit"])


def _safe_csv_value(value):
    """Serialize JSON cells and neutralize spreadsheet formula prefixes."""
    if isinstance(value, (dict, list)):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if not isinstance(value, str):
        return value

    # Spreadsheet programs may trim leading whitespace/control characters
    # before deciding whether a cell is a formula. Prefix an apostrophe when
    # the first meaningful character could start one.
    probe = value.lstrip("\ufeff").lstrip()
    if value[:1] in {"\\t", "\\r", "\\n"} or (probe and probe[0] in {"=", "+", "-", "@"}):
        return "'" + value
    return value


def record_audit(
    db: Session,
    tenant_id: str,
    action: str,
    target_type: str,
    target_id: str | None = None,
    workspace_id: str | None = None,
    metadata: dict | None = None,
) -> None:
    """Stage an audit row in the caller's transaction; never include secrets."""
    db.add(AuditRecord(
        tenant_id=tenant_id,
        workspace_id=workspace_id,
        actor_type="tenant_admin",
        actor_id="bootstrap-admin",
        action=action,
        target_type=target_type,
        target_id=target_id,
        metadata_json=metadata or {},
    ))


def _scope(db: Session, tenant_id: str, workspace_id: str | None):
    org = db.scalar(select(Organization).where(Organization.tenant_id == tenant_id))
    tenant_ids = [tenant_id]
    workspace_ids: list[str] = []
    if org is not None:
        workspaces = db.scalars(select(Workspace).where(Workspace.organization_id == org.id)).all()
        tenant_ids.extend(w.tenant_id for w in workspaces)
        workspace_ids.extend(w.id for w in workspaces)
    if workspace_id is not None and workspace_id not in workspace_ids:
        raise HTTPException(status_code=404, detail="Workspace not found")
    if workspace_id is not None:
        selected = db.scalar(select(Workspace).where(Workspace.id == workspace_id))
        tenant_ids = [selected.tenant_id]
    return tenant_ids, workspace_ids


@router.get("/export")
def export_audit(
    format: str = Query(default="json", pattern="^(json|csv)$"),
    workspace_id: str | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
    since: datetime | None = None,
    until: datetime | None = None,
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Export admin audit metadata and event integrity metadata, excluding event payloads."""
    if since is not None and since.tzinfo is None or until is not None and until.tzinfo is None:
        raise HTTPException(status_code=422, detail="since/until timestamps must include timezone")
    if since and until and since > until:
        raise HTTPException(status_code=422, detail="since must be before until")
    tenant_ids, workspace_ids = _scope(db, tenant_id, workspace_id)
    audits_q = select(AuditRecord).where(AuditRecord.tenant_id.in_(tenant_ids))
    events_q = select(TaskEvent, Task).join(Task, Task.id == TaskEvent.task_id).where(
        TaskEvent.tenant_id.in_(tenant_ids)
    )
    if workspace_id is not None:
        audits_q = audits_q.where(AuditRecord.workspace_id == workspace_id)
    if since:
        audits_q = audits_q.where(AuditRecord.occurred_at >= since)
        events_q = events_q.where(TaskEvent.occurred_at >= since)
    if until:
        audits_q = audits_q.where(AuditRecord.occurred_at <= until)
        events_q = events_q.where(TaskEvent.occurred_at <= until)
    audits = db.scalars(audits_q.order_by(AuditRecord.occurred_at.desc()).limit(limit)).all()
    events = db.execute(events_q.order_by(TaskEvent.occurred_at.desc()).limit(limit)).all()
    rows = []
    for item in audits:
        rows.append({
            "record_type": "admin_audit", "id": item.id, "tenant_id": item.tenant_id,
            "workspace_id": item.workspace_id, "occurred_at": item.occurred_at.isoformat(),
            "actor_type": item.actor_type, "actor_id": item.actor_id, "action": item.action,
            "target_type": item.target_type, "target_id": item.target_id,
            "metadata": item.metadata_json,
        })
    for event, task in events:
        rows.append({
            "record_type": "task_event", "id": event.id, "tenant_id": event.tenant_id,
            "workspace_id": None, "task_id": task.id, "task_title": task.title,
            "sequence": event.sequence, "occurred_at": event.occurred_at.isoformat(),
            "actor_type": event.actor_type, "actor_id": event.actor_id,
            "action": event.event_type, "previous_hash": event.previous_hash,
            "event_hash": event.event_hash, "evidence": event.evidence,
        })
    rows.sort(key=lambda row: row["occurred_at"], reverse=True)
    rows = rows[:limit]
    if format == "csv":
        output = io.StringIO()
        fields = ["record_type", "id", "tenant_id", "workspace_id", "task_id", "task_title",
                  "sequence", "occurred_at", "actor_type", "actor_id", "action",
                  "target_type", "target_id", "previous_hash", "event_hash", "evidence", "metadata"]
        writer = csv.DictWriter(output, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _safe_csv_value(v) for k, v in row.items()})
        return Response(content=output.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": "attachment; filename=agentrellis-audit.csv"})
    return {"count": len(rows), "payloads_included": False, "records": rows}


@router.get("/verification")
def verify_workspace_chains(
    workspace_id: str | None = None,
    limit: int = Query(default=500, ge=1, le=5000),
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Verify each task hash chain in the administrator's organization scope."""
    tenant_ids, _ = _scope(db, tenant_id, workspace_id)
    tasks = db.scalars(select(Task).where(Task.tenant_id.in_(tenant_ids))
                       .order_by(Task.created_at.desc()).limit(limit)).all()
    results = []
    for task in tasks:
        result = verify_task_chain(db, task.tenant_id, task.id)
        results.append({"task_id": task.id, "task_title": task.title, **result})
    return {"task_count": len(results), "valid": all(x["valid"] for x in results), "tasks": results,
            "evidence_bytes_fetched": False,
            "note": "This verifies stored event hashes and links only. Evidence URIs and remote bytes are not fetched or independently authenticated."}
