from __future__ import annotations

import secrets
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from .config import Settings

bearer = HTTPBearer(auto_error=False)


def get_settings() -> Settings:
    return Settings.from_env()


def require_tenant(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
) -> str:
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Bearer token required")
    for token, tenant_id in settings.api_keys.items():
        if secrets.compare_digest(credentials.credentials, token):
            return tenant_id
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API token")


def require_event_identity(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
) -> tuple[str, bool]:
    """Return (tenant_id, is_verifier); verifier keys are restricted to verified outcomes."""
    if credentials is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Bearer token required")
    supplied = credentials.credentials
    for token, tenant_id in settings.api_keys.items():
        if secrets.compare_digest(supplied, token):
            return tenant_id, False
    for token, tenant_id in settings.verifier_keys.items():
        if secrets.compare_digest(supplied, token):
            return tenant_id, True
    raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid API token")
