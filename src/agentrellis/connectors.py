"""Deployment-curated directory. Custom mappings are data, never executable plugins."""

import os
from typing import Literal

from fastapi import HTTPException
from pydantic import Field, TypeAdapter, ValidationError

from .schemas import StrictModel, EventCreate


class Manifest(StrictModel):
    slug: str = Field(pattern=r"^[a-z][a-z0-9-]{1,48}$")
    name: str = Field(min_length=1, max_length=100)
    version: str = Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$")
    state_field: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,49}$")
    mapping: dict[
        str, Literal["tool.started", "tool.failed", "tool.succeeded", "outcome.reported"]
    ] = Field(min_length=1, max_length=30)


class Delivery(StrictModel):
    delivery_id: str = Field(min_length=1, max_length=100)
    data: dict


BUILTINS = [
    {
        "slug": "a2a",
        "name": "A2A task updates",
        "endpoint": "/v1/integrations/a2a/tasks/{task_id}/updates",
    },
    {"slug": "otlp", "name": "OTLP JSON traces", "endpoint": "/v1/traces"},
    {"slug": "mcp", "name": "MCP server", "command": "agentrellis-mcp"},
]


def catalog():
    try:
        entries = TypeAdapter(list[Manifest]).validate_json(
            os.getenv("AGENTRELLIS_CONNECTORS", "[]")
        )
    except ValidationError as exc:
        raise HTTPException(503, "Invalid connector configuration") from exc
    names = [m.slug for m in entries] + [m["slug"] for m in BUILTINS]
    if len(names) != len(set(names)):
        raise HTTPException(503, "Duplicate connector slug")
    return {m.slug: m for m in entries}


def translate(slug: str, delivery: Delivery):
    entry = catalog().get(slug)
    if entry is None:
        raise HTTPException(404, "Unknown connector")
    state = delivery.data.get(entry.state_field)
    if not isinstance(state, str) or state not in entry.mapping:
        raise HTTPException(422, "Unsupported connector state")
    return EventCreate(
        event_type=entry.mapping[state],
        actor_type="tool",
        actor_id=slug,
        payload={"connector_version": entry.version, "state": state},
        idempotency_key=f"connector:{slug}:{delivery.delivery_id}",
    )
