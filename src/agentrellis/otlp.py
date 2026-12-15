"""Translate OpenTelemetry trace JSON spans into AgenTrellis event envelopes.

This adapter is deliberately a translator, not an OTLP receiver. A caller must
still authenticate the tenant and append the returned events through the API.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .schemas import EventCreate

_ALLOWED_TYPES = {
    "task.created", "agent.started", "agent.handoff", "tool.started",
    "tool.succeeded", "tool.failed", "artifact.created", "approval.requested",
    "approval.granted", "outcome.reported", "outcome.verified", "task.failed",
    "task.cancelled",
}


def _any_value(value: dict[str, Any]) -> Any:
    """Decode the common OTLP AnyValue JSON representations."""
    if not isinstance(value, dict):
        raise ValueError("OTLP attribute values must be objects")
    for key in ("stringValue", "boolValue", "intValue", "doubleValue"):
        if key in value:
            raw = value[key]
            if key == "intValue":
                try:
                    return int(raw)
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError("OTLP intValue must contain an integer") from exc
            if key == "doubleValue":
                try:
                    return float(raw)
                except (TypeError, ValueError, OverflowError) as exc:
                    raise ValueError("OTLP doubleValue must contain a number") from exc
            return raw
    if "arrayValue" in value:
        array_value = value["arrayValue"]
        if not isinstance(array_value, dict):
            raise ValueError("OTLP arrayValue must be an object")
        values = array_value.get("values", [])
        if not isinstance(values, list):
            raise ValueError("OTLP arrayValue.values must be an array")
        result = []
        for item in values:
            if not isinstance(item, dict):
                raise ValueError("OTLP arrayValue entries must be objects")
            result.append(_any_value(item.get("value", {})))
        return result
    if "kvlistValue" in value:
        kvlist_value = value["kvlistValue"]
        if not isinstance(kvlist_value, dict):
            raise ValueError("OTLP kvlistValue must be an object")
        return _attributes(kvlist_value.get("values", []))
    if "bytesValue" in value:
        return value["bytesValue"]
    return None


def _attributes(items: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(items, list):
        raise ValueError("OTLP attributes must be an array")
    result: dict[str, Any] = {}
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("OTLP attribute entries must be objects")
        key = item.get("key")
        if isinstance(key, str) and "value" in item:
            result[key] = _any_value(item["value"])
    return result


def _timestamp(nanos: Any) -> datetime:
    try:
        value = int(nanos) / 1_000_000_000
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("OTLP span requires a valid startTimeUnixNano") from exc
    try:
        return datetime.fromtimestamp(value, tz=timezone.utc)
    except (OverflowError, OSError, ValueError) as exc:
        raise ValueError("OTLP timestamp is outside the supported datetime range") from exc


def translate_otlp_traces(document: dict[str, Any], *, max_spans: int = 500) -> list[tuple[str, EventCreate]]:
    """Return ``(task_id, event)`` pairs for spans with AgenTrellis attributes.

    Required span attributes: ``agentrellis.task.id``, ``agentrellis.event.type``.
    Optional: ``agentrellis.actor.type``, ``agentrellis.actor.id`` and
    ``agentrellis.idempotency_key``. Unmapped spans are ignored, never guessed.
    """
    if not isinstance(document, dict):
        raise ValueError("OTLP document must be a JSON object")
    resource_spans = document.get("resourceSpans", [])
    if not isinstance(resource_spans, list):
        raise ValueError("resourceSpans must be an array")

    translated: list[tuple[str, EventCreate]] = []
    seen = 0
    for resource_group in resource_spans:
        if not isinstance(resource_group, dict):
            raise ValueError("resourceSpans entries must be objects")
        resource_data = resource_group.get("resource", {})
        if not isinstance(resource_data, dict):
            raise ValueError("resource must be an object")
        resource = _attributes(resource_data.get("attributes", []))
        scope_groups = resource_group.get("scopeSpans", [])
        if not isinstance(scope_groups, list):
            raise ValueError("scopeSpans must be an array")
        for scope_group in scope_groups:
            if not isinstance(scope_group, dict):
                raise ValueError("scopeSpans entries must be objects")
            spans = scope_group.get("spans", [])
            if not isinstance(spans, list):
                raise ValueError("spans must be an array")
            for span in spans:
                seen += 1
                if seen > max_spans:
                    raise ValueError(f"OTLP batch exceeds {max_spans} spans")
                if not isinstance(span, dict):
                    raise ValueError("span entries must be objects")
                attrs = {**resource, **_attributes(span.get("attributes", []))}
                task_id = attrs.get("agentrellis.task.id")
                event_type = attrs.get("agentrellis.event.type")
                if task_id is None or event_type is None:
                    continue
                if not isinstance(task_id, str) or not task_id or len(task_id) > 200:
                    raise ValueError("agentrellis.task.id must be a non-empty string up to 200 chars")
                if not isinstance(event_type, str) or event_type not in _ALLOWED_TYPES:
                    raise ValueError(f"Unsupported AgenTrellis event type: {event_type}")
                actor_type = attrs.get("agentrellis.actor.type", "agent")
                actor_id = attrs.get("agentrellis.actor.id") or span.get("name") or "unknown"
                payload = {
                    "span_name": span.get("name"),
                    "trace_id": span.get("traceId"),
                    "span_id": span.get("spanId"),
                    "parent_span_id": span.get("parentSpanId"),
                    "status": span.get("status"),
                    "attributes": {k: v for k, v in attrs.items() if not k.startswith("agentrellis.")},
                }
                payload = {k: v for k, v in payload.items() if v is not None}
                event = EventCreate(
                    event_type=event_type,
                    actor_type=actor_type,
                    actor_id=actor_id,
                    occurred_at=_timestamp(span.get("startTimeUnixNano")),
                    payload=payload,
                    idempotency_key=attrs.get("agentrellis.idempotency_key"),
                )
                translated.append((task_id, event))
    return translated
