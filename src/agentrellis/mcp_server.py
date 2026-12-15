"""Optional MCP server exposing a scoped AgenTrellis API connection.

Run with ``agentrellis-mcp`` after installing ``agentrellis-iq[mcp]``.
The configured API key is an ordinary agent key; verifier credentials are
intentionally not accepted or exposed by this server.
"""
from __future__ import annotations

import os
from typing import Any

from mcp.server.fastmcp import FastMCP

from .client import AgenTrellisClient, AgenTrellisError
from .context import build_context_capsule


def _client() -> AgenTrellisClient:
    base_url = os.getenv("AGENTRELLIS_URL", "http://127.0.0.1:8000")
    api_key = os.getenv("AGENTRELLIS_API_KEY")
    if not api_key:
        raise RuntimeError("AGENTRELLIS_API_KEY is required for the AgenTrellis MCP server")
    return AgenTrellisClient(base_url, api_key)


mcp = FastMCP("AgenTrellis IQ")


@mcp.tool()
def create_task(title: str, description: str | None = None) -> dict[str, Any]:
    """Create a task in the authenticated tenant's AgenTrellis ledger."""
    try:
        return _client().create_task(title, description)
    except AgenTrellisError as exc:
        raise RuntimeError(str(exc)) from exc


@mcp.tool()
def append_task_event(
    task_id: str,
    event_type: str,
    actor_type: str,
    actor_id: str,
    payload: dict[str, Any] | None = None,
    evidence: list[dict[str, Any]] | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Append an agent/tool lifecycle event. outcome.verified is forbidden here."""
    if event_type == "outcome.verified":
        raise ValueError("MCP agent credentials cannot verify outcomes; use a separate verifier")
    try:
        return _client().append_event(
            task_id, event_type, actor_type, actor_id, payload, evidence, idempotency_key
        )
    except AgenTrellisError as exc:
        raise RuntimeError(str(exc)) from exc


@mcp.tool()
def get_task(task_id: str) -> dict[str, Any]:
    """Read a task from the authenticated tenant's ledger."""
    try:
        return _client().get_task(task_id)
    except AgenTrellisError as exc:
        raise RuntimeError(str(exc)) from exc


@mcp.tool()
def get_task_events(task_id: str) -> list[dict[str, Any]]:
    """Read the ordered event history for a task."""
    try:
        return _client().get_events(task_id)
    except AgenTrellisError as exc:
        raise RuntimeError(str(exc)) from exc


@mcp.tool()
def get_task_context(task_id: str, include_payloads: bool = False) -> dict[str, Any]:
    """Build a portable, tenant-scoped context capsule for handing work to another agent.

    Event payloads are omitted by default because they may contain sensitive or
    untrusted text. Set include_payloads=true only when the caller is authorized
    to pass those details to the receiving agent. Reported completion is never
    presented as independently verified completion.
    """
    try:
        client = _client()
        task = client.get_task(task_id)
        events = client.get_events(task_id)
        integrity = client.verify_integrity(task_id)
    except AgenTrellisError as exc:
        raise RuntimeError(str(exc)) from exc
    return build_context_capsule(task, events, integrity, include_payloads=include_payloads)


@mcp.tool()
def verify_task_integrity(task_id: str) -> dict[str, Any]:
    """Verify the task's append-only event hash chain; this is not outcome verification."""
    try:
        return _client().verify_integrity(task_id)
    except AgenTrellisError as exc:
        raise RuntimeError(str(exc)) from exc


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
