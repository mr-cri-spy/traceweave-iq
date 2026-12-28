from __future__ import annotations

from datetime import datetime
import json
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TaskCreate(StrictModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=10000)


class TaskRead(StrictModel):
    id: str
    title: str
    description: str | None
    status: str
    created_at: datetime
    updated_at: datetime


class EvidenceRef(StrictModel):
    source_uri: str = Field(min_length=1, max_length=2048)
    sha256: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")
    media_type: str | None = Field(default=None, max_length=200)
    claim: str = Field(min_length=1, max_length=2000)
    collected_at: datetime | None = None

    @field_validator("collected_at")
    @classmethod
    def evidence_timestamp_must_be_aware(cls, value):
        if value is not None and value.tzinfo is None:
            raise ValueError("collected_at must include a timezone")
        return value


class MemoryNote(StrictModel):
    kind: Literal["decision", "lesson", "handoff", "claim", "release"]
    topic: str = Field(pattern=r"^[a-z0-9][a-z0-9._/-]{0,119}$")
    text: str = Field(min_length=1, max_length=2000, pattern=r"\S")

    decision_key: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9._/-]{0,119}$")
    choice: str | None = Field(default=None, pattern=r"^[a-z0-9][a-z0-9._/-]{0,119}$")

    @model_validator(mode="after")
    def decision_fields(self):
        if (self.decision_key is None) != (self.choice is None):
            raise ValueError("decision_key and choice must be supplied together")
        if self.decision_key is not None and self.kind != "decision":
            raise ValueError("Structured choices are only valid for decisions")
        return self


class EventCreate(StrictModel):
    schema_version: Literal["v1"] = "v1"
    event_type: Literal[
        "plan.proposed", "plan.approved", "memory.recorded", "task.created", "agent.started", "agent.handoff", "tool.started", "tool.succeeded",
        "tool.failed", "artifact.created", "approval.requested", "approval.granted",
        "outcome.reported", "outcome.verified", "task.failed", "task.cancelled",
    ]
    actor_type: Literal["user", "agent", "tool", "system"]
    actor_id: str = Field(min_length=1, max_length=200)
    occurred_at: datetime | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    evidence: list[EvidenceRef] = Field(default_factory=list, max_length=50)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("payload")
    @classmethod
    def validate_payload(cls, value):
        try:
            encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError) as exc:
            raise ValueError("payload must contain JSON-compatible values only") from exc
        if len(encoded.encode("utf-8")) > 65536:
            raise ValueError("payload must be 64 KiB or smaller")
        return value

    @model_validator(mode="after")
    def require_evidence_for_verification(self):
        if self.event_type == "memory.recorded":
            MemoryNote.model_validate(self.payload)
        if self.event_type == "outcome.verified" and not self.evidence:
            raise ValueError("outcome.verified requires at least one evidence reference")
        return self

    @field_validator("occurred_at")
    @classmethod
    def normalize_datetime(cls, value):
        if value is not None and value.tzinfo is None:
            raise ValueError("occurred_at must include a timezone")
        # Preserve omission so retries fingerprint the same client request.
        # The service assigns server time only when it creates the first event.
        return value


class EventRead(StrictModel):
    schema_version: str
    id: str
    task_id: str
    sequence: int
    event_type: str
    actor_type: str
    actor_id: str
    occurred_at: datetime
    payload: dict[str, Any]
    evidence: list[EvidenceRef]
    previous_hash: str
    event_hash: str


class IntegrityRead(StrictModel):
    task_id: str
    valid: bool
    event_count: int
    checked_through_sequence: int
    first_invalid_sequence: int | None = None
    message: str


class ApiKeyCreate(StrictModel):
    name: str = Field(min_length=1, max_length=120)
    role: Literal["api", "verifier", "viewer"] = "api"
    workspace_id: str | None = None
    expires_at: datetime | None = None

    @field_validator("expires_at")
    @classmethod
    def expiration_must_be_aware_and_future(cls, value):
        if value is not None:
            from datetime import timezone
            if value.tzinfo is None:
                raise ValueError("expires_at must include a timezone")
            if value <= datetime.now(timezone.utc):
                raise ValueError("expires_at must be in the future")
        return value


class ApiKeyCreated(StrictModel):
    id: str
    name: str
    role: Literal["api", "verifier", "viewer"]
    workspace_id: str | None
    token: str
    expires_at: datetime | None
    created_at: datetime


class ApiKeyRead(StrictModel):
    id: str
    name: str
    role: Literal["api", "verifier", "viewer"]
    workspace_id: str | None
    expires_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class OrganizationCreate(StrictModel):
    name: str = Field(min_length=1, max_length=160)
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class OrganizationRead(StrictModel):
    id: str
    name: str
    slug: str
    created_at: datetime


class WorkspaceCreate(StrictModel):
    project_goal: str | None = Field(default=None, min_length=1, max_length=2000, pattern=r"\S")
    name: str = Field(min_length=1, max_length=160)
    slug: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class WorkspaceRead(StrictModel):
    project_goal: str | None = None
    id: str
    name: str
    slug: str
    created_at: datetime


class WorkspaceMemberCreate(StrictModel):
    principal: str = Field(min_length=1, max_length=200)
    role: Literal["owner", "admin", "operator", "viewer"] = "viewer"
    status: Literal["active", "invited", "suspended"] = "invited"


class WorkspaceMemberRead(StrictModel):
    id: str
    workspace_id: str
    principal: str
    role: Literal["owner", "admin", "operator", "viewer"]
    status: Literal["active", "invited", "suspended"]
    created_at: datetime
