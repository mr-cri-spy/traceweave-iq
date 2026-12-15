"""Small two-agent handoff using the standard-library AgenTrellis SDK.

Set AGENTRELLIS_URL and AGENTRELLIS_API_KEY, start the API, then run:
    python examples/multi_agent_handoff.py

This example records a handoff; it does not invoke or orchestrate model providers.
"""
from __future__ import annotations

import os

from agentrellis.client import AgenTrellisClient


def main() -> None:
    base_url = os.getenv("AGENTRELLIS_URL", "http://127.0.0.1:8000")
    api_key = os.getenv("AGENTRELLIS_API_KEY", "")
    if not api_key:
        raise SystemExit("Set AGENTRELLIS_API_KEY to a tenant-scoped agent key.")

    client = AgenTrellisClient(base_url, api_key)
    task = client.create_task(
        "Prepare an evidence-backed product comparison",
        "Coordinator plans; researcher gathers sources; reviewer checks claims.",
    )
    task_id = task["id"]

    client.append_event(
        task_id,
        "agent.started",
        "agent",
        "coordinator",
        {"role": "coordinator", "next_agent": "researcher"},
        idempotency_key=f"{task_id}:coordinator-started",
    )
    client.append_event(
        task_id,
        "agent.handoff",
        "agent",
        "coordinator",
        {"to": "researcher", "reason": "Collect primary-source evidence"},
        idempotency_key=f"{task_id}:handoff-researcher",
    )
    client.append_event(
        task_id,
        "agent.started",
        "agent",
        "researcher",
        {"role": "researcher", "received_from": "coordinator"},
        idempotency_key=f"{task_id}:researcher-started",
    )

    print(f"Shared task created: {task_id}")
    print("The researcher can now call get_task_context(task_id) through MCP.")
    print("Task status:", client.get_task(task_id)["status"])
    print("Recorded events:", len(client.get_events(task_id)))
    print("Integrity:", client.verify_integrity(task_id)["valid"])


if __name__ == "__main__":
    main()
