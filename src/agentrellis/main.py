from __future__ import annotations

from contextlib import asynccontextmanager
import hashlib
import secrets
from datetime import datetime, timezone
from fastapi import Depends, FastAPI, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from . import __version__
from .db import get_db
from .models import TaskEvent, ApiCredential, Organization, Workspace, WorkspaceMembership
from .schemas import TaskCreate, TaskRead, EventCreate, EventRead, IntegrityRead, ApiKeyCreate, ApiKeyCreated, ApiKeyRead, OrganizationCreate, OrganizationRead, WorkspaceCreate, WorkspaceRead, WorkspaceMemberCreate, WorkspaceMemberRead
from .security import require_tenant, require_writer, require_event_identity, require_admin
from .service import create_task, get_task, append_event, verify_task_chain
from .otlp import translate_otlp_traces
from .a2a import translate_a2a_task_update
from .rooms import router as room_router
from .plans import router as plan_router
from .jobs import router as jobs_router
from .dashboard import router as dashboard_router
from .audit import router as audit_router, record_audit


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Schema is managed by Alembic; API startup must not mutate production schemas.
    yield


app = FastAPI(
    title="AgenTrellis IQ",
    summary="Evidence-first operational ledger for AI agent work",
    description=(
        "A self-hostable API for recording cross-agent task events, handoffs, artifacts, "
        "approvals and independently verified outcomes."
    ),
    version=__version__,
    lifespan=lifespan,
)


class RequestSizeLimitMiddleware:
    """Bound request bodies even when clients omit Content-Length (chunked transfer)."""

    def __init__(self, app, max_bytes: int = 262144):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        content_length = dict(scope.get("headers", [])).get(b"content-length")
        if content_length:
            try:
                declared_size = int(content_length)
            except ValueError:
                declared_size = 0
            if declared_size > self.max_bytes:
                from starlette.responses import JSONResponse
                response = JSONResponse(
                    status_code=413,
                    content={"detail": "Request body exceeds 256 KiB"},
                )
                await response(scope, receive, send)
                return

        body = bytearray()
        more_body = True
        while more_body:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] == "http.request":
                body.extend(message.get("body", b""))
                if len(body) > self.max_bytes:
                    from starlette.responses import JSONResponse
                    response = JSONResponse(
                        status_code=413,
                        content={"detail": "Request body exceeds 256 KiB"},
                    )
                    await response(scope, receive, send)
                    return
                more_body = message.get("more_body", False)

        replayed = False

        async def replay_body():
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return {"type": "http.disconnect"}

        await self.app(scope, replay_body, send)


app.add_middleware(RequestSizeLimitMiddleware, max_bytes=262144)
app.include_router(audit_router)
app.include_router(dashboard_router)
app.include_router(room_router)
app.include_router(plan_router)
app.include_router(jobs_router)


@app.post("/v1/admin/api-keys", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED, tags=["identity"])
def create_api_key(
    body: ApiKeyCreate,
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Create a tenant-scoped API or verifier key; plaintext is returned only once."""
    token = "at_" + secrets.token_urlsafe(32)
    workspace = None
    if body.workspace_id is not None:
        organization = db.scalar(select(Organization).where(Organization.tenant_id == tenant_id))
        if organization is None:
            raise HTTPException(status_code=404, detail="Organization not found")
        workspace = db.scalar(select(Workspace).where(
            Workspace.id == body.workspace_id,
            Workspace.organization_id == organization.id,
        ))
        if workspace is None:
            raise HTTPException(status_code=404, detail="Workspace not found")
    credential = ApiCredential(
        tenant_id=workspace.tenant_id if workspace else tenant_id,
        workspace_id=workspace.id if workspace else None,
        name=body.name,
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        role=body.role,
        expires_at=body.expires_at,
    )
    db.add(credential)
    db.flush()
    record_audit(db, tenant_id, "api_key.created", "api_credential", credential.id, credential.workspace_id, {"name": credential.name, "role": credential.role})
    db.commit()
    db.refresh(credential)
    return {
        "id": credential.id,
        "name": credential.name,
        "role": credential.role,
        "workspace_id": credential.workspace_id,
        "token": token,
        "expires_at": credential.expires_at,
        "created_at": credential.created_at,
    }


@app.get("/v1/admin/api-keys", response_model=list[ApiKeyRead], tags=["identity"])
def list_api_keys(
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    organization = db.scalar(select(Organization).where(Organization.tenant_id == tenant_id))
    tenant_ids = [tenant_id]
    if organization is not None:
        tenant_ids.extend(db.scalars(select(Workspace.tenant_id).where(
            Workspace.organization_id == organization.id
        )).all())
    credentials = db.scalars(
        select(ApiCredential).where(ApiCredential.tenant_id.in_(tenant_ids))
        .order_by(ApiCredential.created_at.desc())
    ).all()
    return credentials


@app.post("/v1/admin/api-keys/{key_id}/rotate", response_model=ApiKeyCreated, tags=["identity"])
def rotate_api_key(
    key_id: str,
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Replace a live database-backed credential's secret without expanding access."""
    from sqlalchemy import update

    organization = db.scalar(select(Organization).where(Organization.tenant_id == tenant_id))
    tenant_ids = [tenant_id]
    if organization is not None:
        tenant_ids.extend(db.scalars(select(Workspace.tenant_id).where(
            Workspace.organization_id == organization.id
        )).all())
    credential = db.scalar(select(ApiCredential).where(
        ApiCredential.id == key_id, ApiCredential.tenant_id.in_(tenant_ids)
    ))
    if credential is None:
        raise HTTPException(404, "API key not found")
    now = datetime.now(timezone.utc)
    expires = credential.expires_at
    if expires and expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if credential.revoked_at is not None or (expires is not None and expires <= now):
        raise HTTPException(409, "Credential is no longer active")
    token = "at_" + secrets.token_urlsafe(32)
    result = db.execute(update(ApiCredential).where(
        ApiCredential.id == key_id, ApiCredential.token_hash == credential.token_hash,
        ApiCredential.revoked_at.is_(None),
    ).values(token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest()))
    if result.rowcount != 1:
        db.rollback()
        raise HTTPException(409, "Credential changed concurrently")
    record_audit(db, tenant_id, "api_key.rotated", "api_credential", key_id,
                 credential.workspace_id, {"role": credential.role})
    db.commit()
    return {"id":credential.id, "name":credential.name, "role":credential.role,
            "workspace_id":credential.workspace_id, "token":token,
            "expires_at":credential.expires_at, "created_at":credential.created_at}


@app.delete("/v1/admin/api-keys/{key_id}", tags=["identity"])
def revoke_api_key(
    key_id: str,
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    organization = db.scalar(select(Organization).where(Organization.tenant_id == tenant_id))
    tenant_ids = [tenant_id]
    if organization is not None:
        tenant_ids.extend(db.scalars(select(Workspace.tenant_id).where(
            Workspace.organization_id == organization.id
        )).all())
    credential = db.scalar(
        select(ApiCredential).where(
            ApiCredential.id == key_id,
            ApiCredential.tenant_id.in_(tenant_ids),
        )
    )
    if credential is None:
        raise HTTPException(status_code=404, detail="API key not found")
    if credential.revoked_at is None:
        credential.revoked_at = datetime.now(timezone.utc)
        record_audit(db, tenant_id, "api_key.revoked", "api_credential", credential.id, credential.workspace_id)
        db.commit()
    return {"revoked": True, "id": credential.id}



@app.post("/v1/admin/organization", response_model=OrganizationRead, status_code=status.HTTP_201_CREATED, tags=["organizations"])
def create_organization(
    body: OrganizationCreate,
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Create the organization owned by this bootstrap administrator."""
    if db.scalar(select(Organization).where(Organization.tenant_id == tenant_id)):
        raise HTTPException(status_code=409, detail="Organization already exists")
    organization = Organization(tenant_id=tenant_id, name=body.name, slug=body.slug)
    db.add(organization)
    db.flush()
    # Preserve existing tenant data and bootstrap keys by making the legacy
    # tenant ID the default workspace's tenant scope.
    db.add(Workspace(
        organization_id=organization.id,
        tenant_id=tenant_id,
        name="Default workspace",
        slug="default",
    ))
    record_audit(db, tenant_id, "organization.created", "organization", organization.id, metadata={"slug": organization.slug})
    db.commit()
    db.refresh(organization)
    return organization


@app.get("/v1/admin/organization", response_model=OrganizationRead, tags=["organizations"])
def read_organization(
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    organization = db.scalar(select(Organization).where(Organization.tenant_id == tenant_id))
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return organization


@app.post("/v1/admin/workspaces", response_model=WorkspaceRead, status_code=status.HTTP_201_CREATED, tags=["organizations"])
def create_workspace(
    body: WorkspaceCreate,
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    organization = db.scalar(select(Organization).where(Organization.tenant_id == tenant_id))
    if organization is None:
        raise HTTPException(status_code=404, detail="Create the organization first")
    workspace = Workspace(
        organization_id=organization.id,
        tenant_id="ws_" + secrets.token_hex(24),
        project_goal=body.project_goal,
        name=body.name,
        slug=body.slug,
    )
    db.add(workspace)
    db.flush()
    record_audit(db, tenant_id, "workspace.created", "workspace", workspace.id, workspace.id, {"slug": workspace.slug})
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Workspace slug already exists") from exc
    db.refresh(workspace)
    return workspace


@app.get("/v1/admin/workspaces", response_model=list[WorkspaceRead], tags=["organizations"])
def list_workspaces(
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    organization = db.scalar(select(Organization).where(Organization.tenant_id == tenant_id))
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    return db.scalars(select(Workspace).where(
        Workspace.organization_id == organization.id
    ).order_by(Workspace.created_at.asc())).all()


@app.post("/v1/admin/workspaces/{workspace_id}/members", response_model=WorkspaceMemberRead, tags=["organizations"])
def upsert_workspace_member(
    workspace_id: str,
    body: WorkspaceMemberCreate,
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    organization = db.scalar(select(Organization).where(Organization.tenant_id == tenant_id))
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    workspace = db.scalar(select(Workspace).where(
        Workspace.id == workspace_id,
        Workspace.organization_id == organization.id,
    ))
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    member = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace_id,
        WorkspaceMembership.principal == body.principal,
    ))
    if member is None:
        member = WorkspaceMembership(workspace_id=workspace_id, principal=body.principal)
        db.add(member)
    member.role = body.role
    member.status = body.status
    db.flush()
    record_audit(db, tenant_id, "workspace_member.upserted", "workspace_member", member.id, workspace_id, {"principal": member.principal, "role": member.role, "status": member.status})
    db.commit()
    db.refresh(member)
    return member


@app.get("/v1/admin/workspaces/{workspace_id}/members", response_model=list[WorkspaceMemberRead], tags=["organizations"])
def list_workspace_members(
    workspace_id: str,
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    organization = db.scalar(select(Organization).where(Organization.tenant_id == tenant_id))
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    workspace = db.scalar(select(Workspace).where(
        Workspace.id == workspace_id,
        Workspace.organization_id == organization.id,
    ))
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    return db.scalars(select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == workspace_id
    ).order_by(WorkspaceMembership.created_at.asc())).all()


@app.delete("/v1/admin/workspaces/{workspace_id}/members/{member_id}", tags=["organizations"])
def remove_workspace_member(
    workspace_id: str,
    member_id: str,
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    organization = db.scalar(select(Organization).where(Organization.tenant_id == tenant_id))
    if organization is None:
        raise HTTPException(status_code=404, detail="Organization not found")
    workspace = db.scalar(select(Workspace).where(
        Workspace.id == workspace_id,
        Workspace.organization_id == organization.id,
    ))
    if workspace is None:
        raise HTTPException(status_code=404, detail="Workspace not found")
    member = db.scalar(select(WorkspaceMembership).where(
        WorkspaceMembership.id == member_id,
        WorkspaceMembership.workspace_id == workspace_id,
    ))
    if member is None:
        raise HTTPException(status_code=404, detail="Workspace member not found")
    record_audit(db, tenant_id, "workspace_member.removed", "workspace_member", member.id, workspace_id, {"principal": member.principal})
    db.delete(member)
    db.commit()
    return {"removed": True, "id": member_id}


@app.get("/health/live", tags=["health"])
def live():
    return {"status": "alive", "service": "agentrellis-iq", "version": __version__}


@app.get("/health/ready", tags=["health"])
def ready(db: Session = Depends(get_db)):
    try:
        db.execute(select(1))
        return {"status": "ready", "database": "connected"}
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Database unavailable") from exc


@app.post("/v1/tasks", response_model=TaskRead, status_code=status.HTTP_201_CREATED, tags=["tasks"])
def post_task(
    body: TaskCreate,
    tenant_id: str = Depends(require_writer),
    db: Session = Depends(get_db),
):
    task = create_task(db, tenant_id, body.title, body.description)
    return task


@app.get("/v1/tasks", response_model=list[TaskRead], tags=["tasks"])
def list_tasks(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    tenant_id: str = Depends(require_tenant),
    db: Session = Depends(get_db),
):
    from .models import Task
    return db.scalars(
        select(Task).where(Task.tenant_id == tenant_id)
        .order_by(Task.created_at.desc()).limit(limit).offset(offset)
    ).all()


@app.get("/v1/tasks/{task_id}", response_model=TaskRead, tags=["tasks"])
def read_task(
    task_id: str,
    tenant_id: str = Depends(require_tenant),
    db: Session = Depends(get_db),
):
    task = get_task(db, tenant_id, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return task


@app.post("/v1/tasks/{task_id}/events", response_model=EventRead, tags=["events"])
def post_event(
    task_id: str,
    body: EventCreate,
    identity: tuple[str, bool] = Depends(require_event_identity),
    db: Session = Depends(get_db),
):
    tenant_id, is_verifier = identity
    task = get_task(db, tenant_id, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    if body.event_type == "outcome.verified" and not is_verifier:
        raise HTTPException(status_code=403, detail="Only a configured verifier credential may verify outcomes")
    if is_verifier and body.event_type != "outcome.verified":
        raise HTTPException(status_code=403, detail="Verifier credentials may only emit outcome.verified")
    try:
        event, replayed = append_event(db, tenant_id, task, body)
        db.commit()
        db.refresh(event)
        return event
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Concurrent or duplicate event conflict") from exc


@app.get("/v1/tasks/{task_id}/events", response_model=list[EventRead], tags=["events"])
def list_events(
    task_id: str,
    limit: int = Query(default=200, ge=1, le=1000),
    after: int = Query(default=0, ge=0),
    tenant_id: str = Depends(require_tenant),
    db: Session = Depends(get_db),
):
    task = get_task(db, tenant_id, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return db.scalars(
        select(TaskEvent).where(
            TaskEvent.tenant_id == tenant_id,
            TaskEvent.task_id == task_id,
            TaskEvent.sequence > after,
        ).order_by(TaskEvent.sequence.asc()).limit(limit)
    ).all()



@app.post("/v1/traces", tags=["opentelemetry"])
def ingest_otlp_traces(
    body: dict,
    tenant_id: str = Depends(require_writer),
    db: Session = Depends(get_db),
):
    """Ingest OTLP/JSON traces carrying explicit AgenTrellis span attributes."""
    try:
        translated = translate_otlp_traces(body)
    except (ValueError, TypeError, KeyError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    appended = []
    replayed = 0
    try:
        for task_id, event_data in translated:
            task = get_task(db, tenant_id, task_id)
            if task is None:
                raise ValueError(f"Task not found in this tenant: {task_id}")
            if event_data.event_type == "outcome.verified":
                raise ValueError("OTLP ingestion cannot emit outcome.verified; use the verifier API")
            event, was_replayed = append_event(db, tenant_id, task, event_data)
            if was_replayed:
                replayed += 1
            else:
                appended.append(event.id)
        db.commit()
    except ValueError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Concurrent or duplicate OTLP event conflict") from exc

    return {
        "accepted": len(appended) + replayed,
        "appended": len(appended),
        "replayed": replayed,
        "ignored": _count_otlp_spans(body) - len(translated),
        "event_ids": appended,
    }


def _count_otlp_spans(document: dict) -> int:
    return sum(
        len(scope.get("spans", []))
        for resource in document.get("resourceSpans", []) if isinstance(resource, dict)
        for scope in resource.get("scopeSpans", []) if isinstance(scope, dict)
    )


@app.post("/v1/integrations/a2a/tasks/{task_id}/updates", response_model=EventRead, tags=["a2a"])
def ingest_a2a_task_update(
    task_id: str,
    body: dict,
    tenant_id: str = Depends(require_writer),
    db: Session = Depends(get_db),
):
    """Ingest a correlated A2A Task or TaskStatusUpdateEvent as one ledger event."""
    task = get_task(db, tenant_id, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    try:
        event_data = translate_a2a_task_update(body)
        event, _replayed = append_event(db, tenant_id, task, event_data)
        db.commit()
        db.refresh(event)
        return event
    except (ValueError, TypeError) as exc:
        db.rollback()
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="Concurrent or duplicate A2A update conflict") from exc



@app.get("/v1/tasks/{task_id}/integrity", response_model=IntegrityRead, tags=["verification"])
def check_integrity(
    task_id: str,
    tenant_id: str = Depends(require_tenant),
    db: Session = Depends(get_db),
):
    task = get_task(db, tenant_id, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return {"task_id": task_id, **verify_task_chain(db, tenant_id, task_id)}
