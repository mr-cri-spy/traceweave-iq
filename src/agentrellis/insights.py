"""Advisory metrics over complete event streams, grouped by task."""

from collections import defaultdict


def scores(streams, skill=None):
    stats = defaultdict(
        lambda: dict(
            verified=0,
            failed=0,
            open=0,
            reported_cost_micros=0,
            cost_samples=0,
            tool_success=0,
            tool_failure=0,
        )
    )
    for events in streams:
        starts = [e for e in events if e.event_type == "agent.started" and e.actor_type == "agent"]
        if len({e.actor_id for e in starts}) != 1:
            continue
        if skill and starts[0].payload.get("skill") != skill:
            continue
        result = events[-1].event_type
        if result == "task.cancelled":
            continue
        row = stats[starts[0].actor_id]
        row[{"outcome.verified": "verified", "task.failed": "failed"}.get(result, "open")] += 1
        for event in events:
            if event.event_type in ("tool.succeeded", "tool.failed"):
                row["tool_success" if event.event_type == "tool.succeeded" else "tool_failure"] += 1
                cost = event.payload.get("cost_usd_micros")
                if type(cost) is int and 0 <= cost <= 10**12:
                    row["reported_cost_micros"] += cost
                    row["cost_samples"] += 1
    rows = []
    for agent, s in sorted(stats.items()):
        count = s["verified"] + s["failed"]
        attempts = s["tool_success"] + s["tool_failure"]
        rows.append(
            {
                "agent": agent,
                **s,
                "resolved": count,
                "verification_pct": round(100 * s["verified"] / count, 2) if count else None,
                "tool_success_pct": round(100 * s["tool_success"] / attempts, 2)
                if attempts
                else None,
            }
        )
    return rows


def warnings_for(streams, topic):
    failures = []
    lessons = []
    for events in streams:
        for e in events:
            if e.payload.get("topic") != topic:
                continue
            source = {"task_id": e.task_id, "sequence": e.sequence}
            if e.event_type in ("tool.failed", "task.failed"):
                failures.append(source)
            elif e.event_type == "memory.recorded" and e.payload["kind"] == "lesson":
                lessons.append({**source, "text": e.payload["text"]})
    return {
        "prior_failures": len(failures),
        "examples": failures[:10],
        "lessons": lessons[:10],
        "review_before_start": bool(failures or lessons),
    }


def conflicts(streams, topic):
    decisions = {}
    structured = {}
    claims = []
    for events in streams:
        active = set()
        for e in events:
            if e.event_type != "memory.recorded" or e.payload["topic"] != topic:
                continue
            kind = e.payload["kind"]
            if kind == "decision":
                decisions[(e.task_id, e.actor_id)] = e.payload["text"].strip()
                if e.payload.get("decision_key"):
                    key = e.payload["decision_key"]
                    structured[(e.task_id, e.actor_id, key)] = {
                        "task_id": e.task_id,
                        "agent": e.actor_id,
                        "sequence": e.sequence,
                        "choice": e.payload["choice"],
                        "text": e.payload["text"],
                    }
            elif kind == "claim":
                active.add(e.actor_id)
            elif kind == "release":
                active.discard(e.actor_id)
        if events[-1].event_type not in ("task.cancelled", "task.failed", "outcome.verified"):
            claims.extend({"task_id": events[-1].task_id, "agent": a} for a in sorted(active))
    by_key = defaultdict(list)
    for (_, _, key), decision in structured.items():
        by_key[key].append(decision)
    contradictory = [
        {"decision_key": key, "choices": sorted({d["choice"] for d in group}), "sources": group}
        for key, group in sorted(by_key.items())
        if len({d["choice"] for d in group}) > 1
    ]
    return {
        "structured_conflicts": contradictory,
        "overlap": len(claims) > 1,
        "claims": claims,
        "different_decisions": len(set(decisions.values())) > 1,
        "decisions": [{"task_id": k[0], "agent": k[1], "text": v} for k, v in decisions.items()],
    }
