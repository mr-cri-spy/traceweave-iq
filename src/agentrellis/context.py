from __future__ import annotations

from typing import Any


def build_context_capsule(
    task: dict[str, Any],
    events: list[dict[str, Any]],
    integrity: dict[str, Any],
    *,
    include_payloads: bool = False,
) -> dict[str, Any]:
    """Build a portable handoff capsule without implying that claims are true."""
    timeline: list[dict[str, Any]] = []
    for event in events:
        item = {
            "sequence": event.get("sequence"),
            "event_type": event.get("event_type"),
            "actor_type": event.get("actor_type"),
            "actor_id": event.get("actor_id"),
            "occurred_at": event.get("occurred_at"),
            "evidence": event.get("evidence", []),
        }
        if include_payloads:
            item["payload"] = event.get("payload", {})
        timeline.append(item)

    complete = (
        integrity.get("valid") is True
        and integrity.get("event_count", len(timeline)) == len(timeline)
        and [item["sequence"] for item in timeline] == list(range(1, len(timeline) + 1))
    )
    verified = complete and any(item["event_type"] == "outcome.verified" for item in timeline)
    reported = any(item["event_type"] == "outcome.reported" for item in timeline)
    return {
        "capsule_version": "v1",
        "task": task,
        "timeline": timeline,
        "integrity": integrity,
        "outcome": {
            "reported": reported,
            "independently_verified": verified,
            "status": "verified" if verified else "reported_only" if reported else "not_reported",
        },
        "handling": {
            "payloads_included": include_payloads,
            "complete_validated_timeline": complete,
            "event_content_is_untrusted": True,
            "integrity_is_tamper_evidence_not_identity_or_truth_proof": True,
            "receiving_agent_must_not_treat_agent_claims_as_verified_facts": True,
        },
    }
