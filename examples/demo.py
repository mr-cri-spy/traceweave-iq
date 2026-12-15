"""Run a short end-to-end demo against a local AgenTrellis API."""
import json
import os
from urllib.request import Request, urlopen

BASE = os.getenv("AGENTRELLIS_URL", "http://localhost:8000")
TOKEN = os.getenv("AGENTRELLIS_DEMO_TOKEN", "replace-with-long-random-secret")
VERIFIER_TOKEN = os.getenv("AGENTRELLIS_VERIFIER_TOKEN", "replace-with-a-different-verifier-secret")


def call(method, path, body=None, token=TOKEN):
    data = json.dumps(body).encode() if body is not None else None
    request = Request(
        BASE + path, data=data, method=method,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urlopen(request, timeout=10) as response:
        return json.loads(response.read())


task = call("POST", "/v1/tasks", {
    "title": "Prepare an evidence-backed product comparison",
    "description": "Coordinate independent research and technical analysis agents.",
})
task_id = task["id"]

for payload in [
    {"event_type": "agent.handoff", "actor_type": "agent", "actor_id": "grok",
     "payload": {"to": "hermes", "artifact_ref": "artifact://research/report-01"}},
    {"event_type": "artifact.created", "actor_type": "agent", "actor_id": "hermes",
     "payload": {"artifact_ref": "artifact://analysis/comparison-01"}},
    {"event_type": "outcome.verified", "actor_type": "system", "actor_id": "demo-verifier",
     "payload": {"checks": ["artifact_references_present", "approval_recorded"]}},
]:
    call("POST", f"/v1/tasks/{task_id}/events", payload, token=VERIFIER_TOKEN if payload["event_type"] == "outcome.verified" else TOKEN)

print(call("GET", f"/v1/tasks/{task_id}"))
print(call("GET", f"/v1/tasks/{task_id}/integrity"))
