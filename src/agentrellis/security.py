from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timezone

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import Settings
from .db import get_db
from .models import ApiCredential, Workspace
from .limits import consume

bearer = HTTPBearer(auto_error=False)


def get_settings() -> Settings:
    return Settings.from_env()


def _unauthorized(detail: str = "Invalid API token"):
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=detail)


def require_reader_identity(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> tuple[str, bool]:
    if credentials is None:
        _unauthorized("Bearer token required")
    supplied = credentials.credentials
    for token, tenant_id in settings.api_keys.items():
        if secrets.compare_digest(supplied, token):
            consume(db, tenant_id, "workspace", settings.requests_per_minute)
            return tenant_id, False
    token_hash = hashlib.sha256(supplied.encode("utf-8")).hexdigest()
    credential = db.scalar(select(ApiCredential).where(ApiCredential.token_hash == token_hash))
    if (
        credential is not None
        and credential.role in {"api", "viewer"}
        and credential.revoked_at is None
    ):
        now = datetime.now(timezone.utc)
        expires_at = credential.expires_at
        if (
            expires_at is None
            or (
                expires_at.replace(tzinfo=timezone.utc) if expires_at.tzinfo is None else expires_at
            )
            > now
        ):
            identity = (credential.tenant_id, credential.role == "viewer")
            consume(db, identity[0], "workspace", settings.requests_per_minute)
            return identity
    from .oidc import viewer_workspace

    workspace_id = viewer_workspace(supplied)
    if workspace_id is not None:
        workspace = db.get(Workspace, workspace_id)
        if workspace is not None:
            tenant = workspace.tenant_id
            consume(db, tenant, "workspace", settings.requests_per_minute)
            return tenant, True
    _unauthorized()


def require_tenant(identity: tuple[str, bool] = Depends(require_reader_identity)) -> str:
    return identity[0]


def require_writer(identity: tuple[str, bool] = Depends(require_reader_identity)) -> str:
    if identity[1]:
        raise HTTPException(status_code=403, detail="Read-only API key")
    return identity[0]


def require_event_identity(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> tuple[str, bool]:
    """Return (tenant_id, is_verifier); verifier credentials can only verify outcomes."""
    if credentials is None:
        _unauthorized("Bearer token required")
    supplied = credentials.credentials
    for token, tenant_id in settings.api_keys.items():
        if secrets.compare_digest(supplied, token):
            consume(db, tenant_id, "workspace", settings.requests_per_minute)
            return tenant_id, False
    for token, tenant_id in settings.verifier_keys.items():
        if secrets.compare_digest(supplied, token):
            consume(db, tenant_id, "workspace", settings.requests_per_minute)
            return tenant_id, True
    token_hash = hashlib.sha256(supplied.encode("utf-8")).hexdigest()
    credential = db.scalar(select(ApiCredential).where(ApiCredential.token_hash == token_hash))
    if credential is not None and credential.revoked_at is None:
        now = datetime.now(timezone.utc)
        expires_at = credential.expires_at
        if (
            expires_at is not None
            and (
                expires_at.replace(tzinfo=timezone.utc) if expires_at.tzinfo is None else expires_at
            )
            <= now
        ):
            _unauthorized()
        if credential.role == "api":
            tenant = credential.tenant_id
            consume(db, tenant, "workspace", settings.requests_per_minute)
            return tenant, False
        if credential.role == "verifier":
            tenant = credential.tenant_id
            consume(db, tenant, "workspace", settings.requests_per_minute)
            return tenant, True
    _unauthorized()


def require_admin(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> str:
    """Bootstrap-only tenant administrator credential, configured out of band."""
    if credentials is None:
        _unauthorized("Admin bearer token required")
    for token, tenant_id in settings.admin_keys.items():
        if secrets.compare_digest(credentials.credentials, token):
            consume(db, tenant_id, "admin", settings.requests_per_minute)
            return tenant_id
    _unauthorized("Invalid admin token")
