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
from .models import TaskEvent, ApiCredential
from .schemas import TaskCreate, TaskRead, EventCreate, EventRead, IntegrityRead, ApiKeyCreate, ApiKeyCreated, ApiKeyRead
from .security import require_tenant, require_event_identity, require_admin
from .service import create_task, get_task, append_event, verify_task_chain
from .otlp import translate_otlp_traces
from .a2a import translate_a2a_task_update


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


@app.post("/v1/admin/api-keys", response_model=ApiKeyCreated, status_code=status.HTTP_201_CREATED, tags=["identity"])
def create_api_key(
    body: ApiKeyCreate,
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Create a tenant-scoped API or verifier key; plaintext is returned only once."""
    token = "at_" + secrets.token_urlsafe(32)
    credential = ApiCredential(
        tenant_id=tenant_id,
        name=body.name,
        token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        role=body.role,
        expires_at=body.expires_at,
    )
    db.add(credential)
    db.commit()
    db.refresh(credential)
    return {
        "id": credential.id,
        "name": credential.name,
        "role": credential.role,
        "token": token,
        "expires_at": credential.expires_at,
        "created_at": credential.created_at,
    }


@app.get("/v1/admin/api-keys", response_model=list[ApiKeyRead], tags=["identity"])
def list_api_keys(
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    credentials = db.scalars(
        select(ApiCredential).where(ApiCredential.tenant_id == tenant_id)
        .order_by(ApiCredential.created_at.desc())
    ).all()
    return credentials


@app.delete("/v1/admin/api-keys/{key_id}", tags=["identity"])
def revoke_api_key(
    key_id: str,
    tenant_id: str = Depends(require_admin),
    db: Session = Depends(get_db),
):
    credential = db.scalar(
        select(ApiCredential).where(
            ApiCredential.id == key_id,
            ApiCredential.tenant_id == tenant_id,
        )
    )
    if credential is None:
        raise HTTPException(status_code=404, detail="API key not found")
    if credential.revoked_at is None:
        credential.revoked_at = datetime.now(timezone.utc)
        db.commit()
    return {"revoked": True, "id": credential.id}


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
    tenant_id: str = Depends(require_tenant),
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
        ).order_by(TaskEvent.sequence.asc()).limit(limit)
    ).all()



@app.post("/v1/traces", tags=["opentelemetry"])
def ingest_otlp_traces(
    body: dict,
    tenant_id: str = Depends(require_tenant),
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
    tenant_id: str = Depends(require_tenant),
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
