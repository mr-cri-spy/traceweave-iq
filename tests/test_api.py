import os
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ["AGENTRELLIS_API_KEYS"] = '{"test-token":"tenant-a","other-token":"tenant-b"}'
os.environ["AGENTRELLIS_VERIFIER_KEYS"] = '{"verify-token":"tenant-a"}'
os.environ["AGENTRELLIS_ADMIN_KEYS"] = '{"admin-token":"tenant-a","other-admin-token":"tenant-b"}'
os.environ["DATABASE_URL"] = "sqlite://"

from agentrellis import main
from agentrellis.db import Base


@pytest.fixture()
def client(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    TestingSession = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(engine)

    def override_db():
        db = TestingSession()
        try:
            yield db
        finally:
            db.close()

    main.app.dependency_overrides[main.get_db] = override_db
    with TestClient(main.app) as test_client:
        test_client.testing_session = TestingSession
        yield test_client
    main.app.dependency_overrides.clear()
    Base.metadata.drop_all(engine)


def auth(token="test-token"):
    return {"Authorization": f"Bearer {token}"}


def test_health(client):
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200


def test_requires_auth(client):
    assert client.post("/v1/tasks", json={"title": "hello"}).status_code == 401


def test_task_event_chain_and_completion(client):
    response = client.post("/v1/tasks", headers=auth(), json={"title": "Research competitor"})
    assert response.status_code == 201
    task = response.json()
    assert task["status"] == "pending"

    event = client.post(
        f"/v1/tasks/{task['id']}/events", headers=auth(),
        json={
            "event_type": "agent.handoff", "actor_type": "agent", "actor_id": "grok",
            "payload": {"to": "hermes", "artifact_ref": "artifact://research/1"},
            "idempotency_key": "handoff-1",
        },
    )
    assert event.status_code == 200
    replay = client.post(
        f"/v1/tasks/{task['id']}/events", headers=auth(),
        json={
            "event_type": "agent.handoff", "actor_type": "agent", "actor_id": "grok",
            "payload": {"to": "hermes", "artifact_ref": "artifact://research/1"},
            "idempotency_key": "handoff-1",
        },
    )
    assert replay.status_code == 200
    assert replay.json()["id"] == event.json()["id"]

    complete = client.post(
        f"/v1/tasks/{task['id']}/events", headers=auth("verify-token"),
        json={"event_type": "outcome.verified", "actor_type": "system",
              "actor_id": "verifier", "payload": {"verification": "artifact_exists"},
              "evidence": [{"source_uri": "artifact://reports/final.pdf",
                            "sha256": "a" * 64, "claim": "Final report exists"}]},
    )
    assert complete.status_code == 200
    current = client.get(f"/v1/tasks/{task['id']}", headers=auth()).json()
    assert current["status"] == "completed"
    integrity = client.get(f"/v1/tasks/{task['id']}/integrity", headers=auth()).json()
    assert integrity["valid"] is True
    assert integrity["event_count"] == 3


def test_tenant_isolation(client):
    response = client.post("/v1/tasks", headers=auth(), json={"title": "private task"})
    task_id = response.json()["id"]
    hidden = client.get(f"/v1/tasks/{task_id}", headers=auth("other-token"))
    assert hidden.status_code == 404


def test_terminal_task_rejects_new_events(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "done"}).json()
    client.post(
        f"/v1/tasks/{task['id']}/events", headers=auth("verify-token"),
        json={"event_type": "outcome.verified", "actor_type": "system",
              "actor_id": "verifier", "payload": {},
              "evidence": [{"source_uri": "artifact://done", "claim": "Task postcondition verified"}]},
    )
    rejected = client.post(
        f"/v1/tasks/{task['id']}/events", headers=auth(),
        json={"event_type": "agent.handoff", "actor_type": "agent",
              "actor_id": "agent-x", "payload": {}},
    )
    assert rejected.status_code == 409


def test_idempotency_replay_without_occurred_at_uses_original_event(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "stable retry"}).json()
    request = {
        "event_type": "agent.handoff",
        "actor_type": "agent",
        "actor_id": "agent-a",
        "payload": {"to": "agent-b"},
        "idempotency_key": "stable-retry-key",
    }
    first = client.post(f"/v1/tasks/{task['id']}/events", headers=auth(), json=request)
    replay = client.post(f"/v1/tasks/{task['id']}/events", headers=auth(), json=request)

    assert first.status_code == 200
    assert replay.status_code == 200
    assert replay.json()["id"] == first.json()["id"]
    assert replay.json()["sequence"] == first.json()["sequence"]
    events = client.get(f"/v1/tasks/{task['id']}/events", headers=auth()).json()
    assert len(events) == 2  # task.created plus exactly one handoff
    assert client.get(f"/v1/tasks/{task['id']}/integrity", headers=auth()).json()["valid"] is True


def test_idempotency_key_rejects_changed_payload(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "idempotency"}).json()
    first = client.post(
        f"/v1/tasks/{task['id']}/events", headers=auth(),
        json={"event_type": "agent.handoff", "actor_type": "agent",
              "actor_id": "agent-a", "payload": {"to": "agent-b"},
              "idempotency_key": "same-key"},
    )
    second = client.post(
        f"/v1/tasks/{task['id']}/events", headers=auth(),
        json={"event_type": "agent.handoff", "actor_type": "agent",
              "actor_id": "agent-a", "payload": {"to": "agent-c"},
              "idempotency_key": "same-key"},
    )
    assert first.status_code == 200
    assert second.status_code == 409


def test_payload_size_is_limited(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "payload limit"}).json()
    response = client.post(
        f"/v1/tasks/{task['id']}/events", headers=auth(),
        json={"event_type": "artifact.created", "actor_type": "agent",
              "actor_id": "agent-a", "payload": {"data": "x" * 70000}},
    )
    assert response.status_code == 422


def test_agent_token_cannot_mark_outcome_verified(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "verification boundary"}).json()
    response = client.post(
        f"/v1/tasks/{task['id']}/events", headers=auth(),
        json={"event_type": "outcome.verified", "actor_type": "agent",
              "actor_id": "self-reported-agent", "payload": {"done": True},
              "evidence": [{"source_uri": "artifact://self-report", "claim": "Agent says done"}]},
    )
    assert response.status_code == 403


def test_verified_outcome_requires_evidence(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "evidence required"}).json()
    response = client.post(
        f"/v1/tasks/{task['id']}/events", headers=auth("verify-token"),
        json={"event_type": "outcome.verified", "actor_type": "system",
              "actor_id": "verifier", "payload": {}},
    )
    assert response.status_code == 422


def test_integrity_endpoint_detects_event_mutation(client):
    from sqlalchemy import select
    from agentrellis.models import TaskEvent

    task = client.post("/v1/tasks", headers=auth(), json={"title": "tamper test"}).json()
    session = client.testing_session()
    try:
        event = session.scalar(select(TaskEvent).where(TaskEvent.task_id == task["id"]))
        event.payload = {"reason": "silently altered"}
        session.commit()
    finally:
        session.close()
    result = client.get(f"/v1/tasks/{task['id']}/integrity", headers=auth()).json()
    assert result["valid"] is False
    assert result["first_invalid_sequence"] == 1


def test_hash_chain_normalizes_non_utc_timestamps(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "timezone test"}).json()
    event = client.post(
        f"/v1/tasks/{task['id']}/events", headers=auth(),
        json={
            "event_type": "agent.started", "actor_type": "agent", "actor_id": "agent-tz",
            "occurred_at": "2026-12-14T10:00:00+05:30",
            "payload": {"timezone": "non-UTC"},
        },
    )
    assert event.status_code == 200
    integrity = client.get(f"/v1/tasks/{task['id']}/integrity", headers=auth()).json()
    assert integrity["valid"] is True


def test_verifier_credential_is_least_privilege(client):
    # A verifier key must not grant general tenant access or ordinary event-write access.
    assert client.get("/v1/tasks", headers=auth("verify-token")).status_code == 401
    task = client.post("/v1/tasks", headers=auth(), json={"title": "verifier scope"}).json()
    denied = client.post(
        f"/v1/tasks/{task['id']}/events", headers=auth("verify-token"),
        json={"event_type": "agent.started", "actor_type": "agent", "actor_id": "verifier", "payload": {}},
    )
    assert denied.status_code == 403


def test_otlp_translation_maps_only_explicit_agentrellis_spans():
    from agentrellis.otlp import translate_otlp_traces

    document = {
        "resourceSpans": [{
            "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "worker"}}]},
            "scopeSpans": [{"spans": [
                {
                    "name": "search_tool",
                    "traceId": "trace-1",
                    "spanId": "span-1",
                    "startTimeUnixNano": "1735689600000000000",
                    "attributes": [
                        {"key": "agentrellis.task.id", "value": {"stringValue": "task-123"}},
                        {"key": "agentrellis.event.type", "value": {"stringValue": "tool.succeeded"}},
                        {"key": "agentrellis.actor.id", "value": {"stringValue": "browser-agent"}},
                        {"key": "http.status_code", "value": {"intValue": "200"}},
                    ],
                },
                {"name": "unrelated_span", "startTimeUnixNano": "1735689600000000000", "attributes": []},
            ]}],
        }],
    }
    translated = translate_otlp_traces(document)
    assert len(translated) == 1
    task_id, event = translated[0]
    assert task_id == "task-123"
    assert event.event_type == "tool.succeeded"
    assert event.actor_id == "browser-agent"
    assert event.payload["attributes"]["http.status_code"] == 200


def test_otlp_translation_rejects_unknown_event_type_and_oversized_batch():
    from agentrellis.otlp import translate_otlp_traces

    span = {
        "name": "span", "startTimeUnixNano": "1735689600000000000",
        "attributes": [
            {"key": "agentrellis.task.id", "value": {"stringValue": "t1"}},
            {"key": "agentrellis.event.type", "value": {"stringValue": "made.up"}},
        ],
    }
    doc = {"resourceSpans": [{"scopeSpans": [{"spans": [span]}]}]}
    with pytest.raises(ValueError, match="Unsupported"):
        translate_otlp_traces(doc)
    valid_span = {
        "name": "span", "startTimeUnixNano": "1735689600000000000",
        "attributes": [
            {"key": "agentrellis.task.id", "value": {"stringValue": "t1"}},
            {"key": "agentrellis.event.type", "value": {"stringValue": "agent.started"}},
        ],
    }
    with pytest.raises(ValueError, match="exceeds"):
        translate_otlp_traces({"resourceSpans": [{"scopeSpans": [{"spans": [valid_span, valid_span]}]}]}, max_spans=1)


def test_otlp_http_ingestion_appends_explicit_spans_and_ignores_unmarked(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "OTLP ingest"}).json()
    span = {
        "name": "browser.search", "traceId": "trace-1", "spanId": "span-1",
        "startTimeUnixNano": "1735689600000000000",
        "attributes": [
            {"key": "agentrellis.task.id", "value": {"stringValue": task["id"]}},
            {"key": "agentrellis.event.type", "value": {"stringValue": "tool.succeeded"}},
            {"key": "agentrellis.actor.id", "value": {"stringValue": "browser-agent"}},
            {"key": "http.status_code", "value": {"intValue": "200"}},
        ],
    }
    document = {"resourceSpans": [{"scopeSpans": [{"spans": [
        span, {"name": "unrelated", "attributes": []},
    ]}]}]}
    response = client.post("/v1/traces", headers=auth(), json=document)
    assert response.status_code == 200, response.text
    assert response.json()["accepted"] == 1
    assert response.json()["appended"] == 1
    assert response.json()["ignored"] == 1
    events = client.get(f"/v1/tasks/{task['id']}/events", headers=auth()).json()
    assert events[-1]["event_type"] == "tool.succeeded"
    assert events[-1]["payload"]["trace_id"] == "trace-1"
    assert client.get(f"/v1/tasks/{task['id']}/integrity", headers=auth()).json()["valid"] is True


def test_otlp_http_ingestion_requires_auth_and_is_atomic(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "OTLP atomic"}).json()
    span = {
        "name": "agent.run", "startTimeUnixNano": "1735689600000000000",
        "attributes": [
            {"key": "agentrellis.task.id", "value": {"stringValue": task["id"]}},
            {"key": "agentrellis.event.type", "value": {"stringValue": "agent.started"}},
        ],
    }
    doc = {"resourceSpans": [{"scopeSpans": [{"spans": [span]}]}]}
    assert client.post("/v1/traces", json=doc).status_code == 401
    invalid = {"resourceSpans": [{"scopeSpans": [{"spans": [span, {
        **span, "attributes": [
            {"key": "agentrellis.task.id", "value": {"stringValue": "missing-task"}},
            {"key": "agentrellis.event.type", "value": {"stringValue": "agent.started"}},
        ],
    }]}]}]}
    response = client.post("/v1/traces", headers=auth(), json=invalid)
    assert response.status_code == 409
    events = client.get(f"/v1/tasks/{task['id']}/events", headers=auth()).json()
    assert len(events) == 1  # only task.created; failed batch committed nothing


def test_a2a_mapper_preserves_reported_vs_verified_boundary():
    from agentrellis.a2a import translate_a2a_task_update

    event = translate_a2a_task_update(
        {"id": "remote-task-1", "contextId": "ctx-1", "status": {"state": "completed"}},
        actor_id="a2a-worker",
    )
    assert event.event_type == "outcome.reported"
    assert event.payload["protocol"] == "a2a"
    assert event.payload["a2a_task_id"] == "remote-task-1"


def test_a2a_mapper_does_not_guess_unmapped_states():
    from agentrellis.a2a import translate_a2a_task_update

    auth_required = translate_a2a_task_update(
        {"id": "remote-task-1", "status": {"state": "auth-required"}},
        actor_id="a2a-worker",
    )
    assert auth_required.event_type == "approval.requested"
    with pytest.raises(ValueError, match="Unsupported or unmapped"):
        translate_a2a_task_update(
            {"id": "remote-task-1", "status": {"state": "future-state"}},
            actor_id="a2a-worker",
        )


def test_request_size_limit_rejects_oversized_body(client):
    response = client.post(
        "/v1/tasks", headers=auth(),
        content=b"{" + (b" " * (262144 + 1)) + b"}",
    )
    assert response.status_code == 413


def test_otlp_translation_rejects_out_of_range_timestamp():
    from agentrellis.otlp import translate_otlp_traces

    span = {
        "name": "bad-time", "startTimeUnixNano": "999999999999999999999999999999",
        "attributes": [
            {"key": "agentrellis.task.id", "value": {"stringValue": "task-1"}},
            {"key": "agentrellis.event.type", "value": {"stringValue": "agent.started"}},
        ],
    }
    with pytest.raises(ValueError, match="timestamp"):
        translate_otlp_traces({"resourceSpans": [{"scopeSpans": [{"spans": [span]}]}]})


def test_a2a_task_status_update_ingestion_is_idempotent_and_not_verified(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "A2A adapter"}).json()
    update = {
        "taskId": "remote-task-42",
        "contextId": "remote-context-9",
        "status": {"state": "completed"},
        "final": True,
    }
    first = client.post(
        f"/v1/integrations/a2a/tasks/{task['id']}/updates",
        headers=auth(), json=update,
    )
    second = client.post(
        f"/v1/integrations/a2a/tasks/{task['id']}/updates",
        headers=auth(), json=update,
    )
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.json()["id"] == second.json()["id"]
    assert first.json()["event_type"] == "outcome.reported"
    assert first.json()["payload"]["a2a_task_id"] == "remote-task-42"
    assert client.get(f"/v1/tasks/{task['id']}", headers=auth()).json()["status"] == "pending"


def test_a2a_repeated_state_transitions_use_status_timestamp_for_idempotency(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "A2A repeated states"}).json()
    endpoint = f"/v1/integrations/a2a/tasks/{task['id']}/updates"

    first_working = {
        "taskId": "remote-repeated-state",
        "contextId": "context-repeated-state",
        "status": {"state": "working", "timestamp": "2026-12-16T10:00:00Z"},
    }
    waiting = {
        **first_working,
        "status": {"state": "input-required", "timestamp": "2026-12-16T10:01:00Z"},
    }
    second_working = {
        **first_working,
        "status": {"state": "working", "timestamp": "2026-12-16T10:02:00Z"},
    }

    first = client.post(endpoint, headers=auth(), json=first_working)
    middle = client.post(endpoint, headers=auth(), json=waiting)
    second = client.post(endpoint, headers=auth(), json=second_working)
    replay = client.post(endpoint, headers=auth(), json=second_working)

    assert [r.status_code for r in (first, middle, second, replay)] == [200, 200, 200, 200]
    assert first.json()["id"] != second.json()["id"]
    assert replay.json()["id"] == second.json()["id"]
    assert second.json()["occurred_at"].startswith("2026-12-16T10:02:00")

    events = client.get(f"/v1/tasks/{task['id']}/events", headers=auth()).json()
    assert [event["event_type"] for event in events] == [
        "task.created", "agent.started", "approval.requested", "agent.started"
    ]
    assert [event["sequence"] for event in events] == [1, 2, 3, 4]
    assert client.get(f"/v1/tasks/{task['id']}/integrity", headers=auth()).json()["valid"] is True


def test_a2a_status_timestamp_must_be_timezone_aware(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "A2A timestamp validation"}).json()
    response = client.post(
        f"/v1/integrations/a2a/tasks/{task['id']}/updates",
        headers=auth(),
        json={
            "taskId": "remote-naive-timestamp",
            "status": {"state": "working", "timestamp": "2026-12-16T10:00:00"},
        },
    )
    assert response.status_code == 422


def test_a2a_task_update_tenant_isolation_and_state_mapping(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "A2A isolation"}).json()
    hidden = client.post(
        f"/v1/integrations/a2a/tasks/{task['id']}/updates",
        headers=auth("other-token"),
        json={"id": "remote-1", "status": {"state": "working"}},
    )
    assert hidden.status_code == 404

    response = client.post(
        f"/v1/integrations/a2a/tasks/{task['id']}/updates",
        headers=auth(),
        json={"id": "remote-1", "status": {"state": "input-required"}},
    )
    assert response.status_code == 200
    assert response.json()["event_type"] == "approval.requested"


def test_a2a_unknown_state_is_rejected(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "A2A invalid"}).json()
    response = client.post(
        f"/v1/integrations/a2a/tasks/{task['id']}/updates",
        headers=auth(),
        json={"id": "remote-1", "status": {"state": "future-state"}},
    )
    assert response.status_code == 422


def test_optional_mcp_server_module_imports():
    # CI installs the dev extra, which includes the optional MCP SDK.
    pytest.importorskip("mcp")
    import agentrellis.mcp_server  # noqa: F401


@pytest.mark.parametrize(
    ("state", "expected_event"),
    [
        ("submitted", "agent.started"),
        ("working", "agent.started"),
        ("input-required", "approval.requested"),
        ("auth-required", "approval.requested"),
        ("completed", "outcome.reported"),
        ("failed", "task.failed"),
        ("rejected", "task.failed"),
        ("canceled", "task.cancelled"),
        ("cancelled", "task.cancelled"),
    ],
)
def test_a2a_state_mapping_is_explicit(state, expected_event):
    from agentrellis.a2a import translate_a2a_task_update

    event = translate_a2a_task_update(
        {"taskId": "remote-1", "status": {"state": state}}
    )
    assert event.event_type == expected_event
    assert event.idempotency_key.startswith("a2a:")
    assert event.event_type != "outcome.verified"


def test_a2a_endpoint_rejects_verifier_credential(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "A2A verifier boundary"}).json()
    response = client.post(
        f"/v1/integrations/a2a/tasks/{task['id']}/updates",
        headers=auth("verify-token"),
        json={"taskId": "remote-1", "status": {"state": "completed"}},
    )
    assert response.status_code == 401


def test_context_capsule_omits_payloads_and_distinguishes_reported_outcome():
    from agentrellis.context import build_context_capsule

    capsule = build_context_capsule(
        {"id": "task-1", "title": "Research"},
        [{"sequence": 1, "event_type": "outcome.reported", "actor_type": "agent",
          "actor_id": "agent-a", "payload": {"private": "secret"}, "evidence": []}],
        {"valid": True, "event_count": 1},
    )
    assert capsule["outcome"] == {
        "reported": True, "independently_verified": False, "status": "reported_only"
    }
    assert "payload" not in capsule["timeline"][0]
    assert capsule["handling"]["event_content_is_untrusted"] is True


def test_context_capsule_payloads_are_explicit_opt_in_and_verified_is_separate():
    from agentrellis.context import build_context_capsule

    event = {"sequence": 1, "event_type": "outcome.verified", "actor_type": "system",
             "actor_id": "verifier", "payload": {"check": "passed"}, "evidence": [{"claim": "passed"}]}
    capsule = build_context_capsule({}, [event], {"valid": True}, include_payloads=True)
    assert capsule["outcome"]["status"] == "verified"
    assert capsule["timeline"][0]["payload"] == {"check": "passed"}
    assert capsule["handling"]["payloads_included"] is True


def test_tenant_isolation_covers_task_lists_events_integrity_and_event_writes(client):
    # Tenant B must not discover, inspect, append to, or verify Tenant A's task.
    task = client.post(
        "/v1/tasks", headers=auth("test-token"), json={"title": "tenant-a secret"}
    ).json()
    task_id = task["id"]

    tenant_b_tasks = client.get("/v1/tasks", headers=auth("other-token"))
    assert tenant_b_tasks.status_code == 200
    assert all(item["id"] != task_id for item in tenant_b_tasks.json())

    assert client.get(f"/v1/tasks/{task_id}", headers=auth("other-token")).status_code == 404
    assert client.get(
        f"/v1/tasks/{task_id}/events", headers=auth("other-token")
    ).status_code == 404
    assert client.get(
        f"/v1/tasks/{task_id}/integrity", headers=auth("other-token")
    ).status_code == 404

    denied_write = client.post(
        f"/v1/tasks/{task_id}/events",
        headers=auth("other-token"),
        json={
            "event_type": "agent.started",
            "actor_type": "agent",
            "actor_id": "tenant-b-agent",
            "payload": {"attempt": "cross-tenant"},
        },
    )
    assert denied_write.status_code == 404

    # The failed cross-tenant write must not alter the owner's event history.
    owner_events = client.get(
        f"/v1/tasks/{task_id}/events", headers=auth("test-token")
    )
    assert owner_events.status_code == 200
    assert len(owner_events.json()) == 1
    assert owner_events.json()[0]["event_type"] == "task.created"


def test_idempotency_keys_are_scoped_to_the_authenticated_tenant(client):
    task_a = client.post(
        "/v1/tasks", headers=auth("test-token"), json={"title": "tenant-a"}
    ).json()
    task_b = client.post(
        "/v1/tasks", headers=auth("other-token"), json={"title": "tenant-b"}
    ).json()

    event_a = client.post(
        f"/v1/tasks/{task_a['id']}/events",
        headers=auth("test-token"),
        json={
            "event_type": "agent.handoff",
            "actor_type": "agent",
            "actor_id": "agent-a",
            "payload": {"to": "worker-a"},
            "idempotency_key": "same-tenant-local-key",
        },
    )
    event_b = client.post(
        f"/v1/tasks/{task_b['id']}/events",
        headers=auth("other-token"),
        json={
            "event_type": "agent.handoff",
            "actor_type": "agent",
            "actor_id": "agent-b",
            "payload": {"to": "worker-b"},
            "idempotency_key": "same-tenant-local-key",
        },
    )

    assert event_a.status_code == 200
    assert event_b.status_code == 200
    assert event_a.json()["id"] != event_b.json()["id"]

    replay_b = client.post(
        f"/v1/tasks/{task_b['id']}/events",
        headers=auth("other-token"),
        json={
            "event_type": "agent.handoff",
            "actor_type": "agent",
            "actor_id": "agent-b",
            "payload": {"to": "worker-b"},
            "idempotency_key": "same-tenant-local-key",
        },
    )
    assert replay_b.status_code == 200
    assert replay_b.json()["id"] == event_b.json()["id"]



def test_admin_managed_api_key_lifecycle_and_one_time_secret(client):
    created = client.post(
        "/v1/admin/api-keys",
        headers=auth("admin-token"),
        json={"name": "CI agent key", "role": "api"},
    )
    assert created.status_code == 201, created.text
    data = created.json()
    assert data["token"].startswith("at_")
    assert "token_hash" not in data

    listed = client.get("/v1/admin/api-keys", headers=auth("admin-token"))
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert "token" not in listed.json()[0]
    assert "token_hash" not in listed.json()[0]

    task = client.post(
        "/v1/tasks", headers=auth(data["token"]), json={"title": "managed key task"}
    )
    assert task.status_code == 201

    revoked = client.delete(
        f"/v1/admin/api-keys/{data['id']}", headers=auth("admin-token")
    )
    assert revoked.status_code == 200
    assert client.get("/v1/tasks", headers=auth(data["token"])).status_code == 401


def test_admin_managed_verifier_key_is_least_privilege(client):
    created = client.post(
        "/v1/admin/api-keys",
        headers=auth("admin-token"),
        json={"name": "CI verifier", "role": "verifier"},
    )
    assert created.status_code == 201, created.text
    token = created.json()["token"]
    task = client.post("/v1/tasks", headers=auth(), json={"title": "verifier key"}).json()

    assert client.get("/v1/tasks", headers=auth(token)).status_code == 401
    denied = client.post(
        f"/v1/tasks/{task['id']}/events",
        headers=auth(token),
        json={"event_type": "agent.started", "actor_type": "agent", "actor_id": "worker", "payload": {}},
    )
    assert denied.status_code == 403
    verified = client.post(
        f"/v1/tasks/{task['id']}/events",
        headers=auth(token),
        json={
            "event_type": "outcome.verified",
            "actor_type": "system",
            "actor_id": "verifier",
            "payload": {"check": "passed"},
            "evidence": [{"source_uri": "artifact://checked", "claim": "Checked"}],
        },
    )
    assert verified.status_code == 200


def test_admin_keys_are_tenant_scoped_and_not_accepted_as_api_keys(client):
    assert client.get("/v1/tasks", headers=auth("admin-token")).status_code == 401
    other_admin = client.post(
        "/v1/admin/api-keys",
        headers=auth("admin-token"),
        json={"name": "workspace key"},
    )
    assert other_admin.status_code == 201
    created = other_admin.json()
    assert client.delete(
        f"/v1/admin/api-keys/{created['id']}", headers=auth("other-admin-token")
    ).status_code == 404


def test_database_api_key_is_stored_as_digest_and_expires(client):
    import hashlib
    from datetime import datetime, timezone
    from sqlalchemy import select
    from agentrellis.models import ApiCredential

    created = client.post(
        "/v1/admin/api-keys",
        headers=auth("admin-token"),
        json={"name": "expiring integration key", "expires_at": "2099-01-01T00:00:00Z"},
    )
    assert created.status_code == 201, created.text
    token = created.json()["token"]

    session = client.testing_session()
    try:
        credential = session.scalar(
            select(ApiCredential).where(ApiCredential.id == created.json()["id"])
        )
        assert credential.token_hash == hashlib.sha256(token.encode("utf-8")).hexdigest()
        assert token not in credential.token_hash
        credential.expires_at = datetime(2000, 1, 1, tzinfo=timezone.utc)
        session.commit()
    finally:
        session.close()

    assert client.get("/v1/tasks", headers=auth(token)).status_code == 401


def test_api_key_creation_rejects_naive_or_expired_expiration(client):
    naive = client.post(
        "/v1/admin/api-keys",
        headers=auth("admin-token"),
        json={"name": "naive expiry", "expires_at": "2099-01-01T00:00:00"},
    )
    expired = client.post(
        "/v1/admin/api-keys",
        headers=auth("admin-token"),
        json={"name": "expired key", "expires_at": "2000-01-01T00:00:00Z"},
    )
    assert naive.status_code == 422
    assert expired.status_code == 422


def test_organization_workspace_and_membership_management(client):
    organization = client.post(
        "/v1/admin/organization",
        headers=auth("admin-token"),
        json={"name": "Tenant A Engineering", "slug": "tenant-a-engineering"},
    )
    assert organization.status_code == 201, organization.text
    assert client.get("/v1/admin/organization", headers=auth("admin-token")).status_code == 200

    workspaces = client.get("/v1/admin/workspaces", headers=auth("admin-token"))
    assert workspaces.status_code == 200
    assert len(workspaces.json()) == 1
    default_workspace = workspaces.json()[0]
    assert default_workspace["slug"] == "default"

    created = client.post(
        "/v1/admin/workspaces",
        headers=auth("admin-token"),
        json={"name": "Research", "slug": "research"},
    )
    assert created.status_code == 201, created.text
    workspace = created.json()
    assert workspace["slug"] == "research"
    assert workspace["id"] != default_workspace["id"]

    member = client.post(
        f"/v1/admin/workspaces/{workspace['id']}/members",
        headers=auth("admin-token"),
        json={"principal": "engineer@example.test", "role": "operator", "status": "active"},
    )
    assert member.status_code == 200, member.text
    assert member.json()["role"] == "operator"
    members = client.get(
        f"/v1/admin/workspaces/{workspace['id']}/members",
        headers=auth("admin-token"),
    )
    assert [item["principal"] for item in members.json()] == ["engineer@example.test"]

    updated = client.post(
        f"/v1/admin/workspaces/{workspace['id']}/members",
        headers=auth("admin-token"),
        json={"principal": "engineer@example.test", "role": "admin", "status": "active"},
    )
    assert updated.status_code == 200
    assert updated.json()["role"] == "admin"
    removed = client.delete(
        f"/v1/admin/workspaces/{workspace['id']}/members/{member.json()['id']}",
        headers=auth("admin-token"),
    )
    assert removed.status_code == 200
    assert client.get(
        f"/v1/admin/workspaces/{workspace['id']}/members",
        headers=auth("admin-token"),
    ).json() == []


def test_workspace_api_keys_are_scoped_and_admin_can_manage_them(client):
    organization = client.post(
        "/v1/admin/organization",
        headers=auth("admin-token"),
        json={"name": "Tenant A", "slug": "tenant-a"},
    )
    assert organization.status_code == 201
    workspace = client.post(
        "/v1/admin/workspaces",
        headers=auth("admin-token"),
        json={"name": "Isolated Workspace", "slug": "isolated"},
    ).json()

    created = client.post(
        "/v1/admin/api-keys",
        headers=auth("admin-token"),
        json={"name": "workspace agent", "role": "api", "workspace_id": workspace["id"]},
    )
    assert created.status_code == 201, created.text
    token = created.json()["token"]

    task = client.post("/v1/tasks", headers=auth(token), json={"title": "workspace task"})
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]
    assert client.get(f"/v1/tasks/{task_id}", headers=auth()).status_code == 404
    assert client.get(f"/v1/tasks/{task_id}", headers=auth(token)).status_code == 200

    listed = client.get("/v1/admin/api-keys", headers=auth("admin-token"))
    assert any(item["id"] == created.json()["id"] for item in listed.json())
    revoked = client.delete(
        f"/v1/admin/api-keys/{created.json()['id']}",
        headers=auth("admin-token"),
    )
    assert revoked.status_code == 200
    assert client.get("/v1/tasks", headers=auth(token)).status_code == 401


def test_organization_and_workspace_admin_boundaries(client):
    assert client.get("/v1/admin/workspaces", headers=auth("other-admin-token")).status_code == 404
    organization = client.post(
        "/v1/admin/organization",
        headers=auth("admin-token"),
        json={"name": "Tenant A", "slug": "tenant-a"},
    )
    assert organization.status_code == 201
    workspace = client.post(
        "/v1/admin/workspaces",
        headers=auth("admin-token"),
        json={"name": "Private", "slug": "private"},
    ).json()
    assert client.get(
        f"/v1/admin/workspaces/{workspace['id']}/members",
        headers=auth("other-admin-token"),
    ).status_code == 404



def test_admin_audit_export_and_integrity_verification(client):
    organization = client.post(
        "/v1/admin/organization",
        headers=auth("admin-token"),
        json={"name": "Audit Tenant", "slug": "audit-tenant"},
    )
    assert organization.status_code == 201, organization.text

    task = client.post("/v1/tasks", headers=auth(), json={"title": "Audited task"})
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]
    event = client.post(
        f"/v1/tasks/{task_id}/events",
        headers=auth(),
        json={
            "event_type": "agent.started",
            "actor_type": "agent",
            "actor_id": "agent-a",
            "payload": {"private_note": "must-not-export"},
            "evidence": [],
        },
    )
    assert event.status_code == 200, event.text

    exported = client.get("/v1/admin/audit/export", headers=auth("admin-token"))
    assert exported.status_code == 200, exported.text
    body = exported.json()
    assert body["payloads_included"] is False
    assert any(row["action"] == "organization.created" for row in body["records"])
    event_rows = [row for row in body["records"] if row["record_type"] == "task_event"]
    assert event_rows
    assert "payload" not in event_rows[0]
    assert "must-not-export" not in exported.text

    csv_export = client.get(
        "/v1/admin/audit/export?format=csv",
        headers=auth("admin-token"),
    )
    assert csv_export.status_code == 200
    assert "event_hash" in csv_export.text

    verification = client.get(
        "/v1/admin/audit/verification",
        headers=auth("admin-token"),
    )
    assert verification.status_code == 200, verification.text
    assert verification.json()["valid"] is True
    assert verification.json()["evidence_bytes_fetched"] is False

    assert client.get(
        "/v1/admin/audit/export",
        headers=auth("other-admin-token"),
    ).json()["count"] == 0



def test_audit_csv_export_neutralizes_spreadsheet_formula_cells(client):
    import csv
    import io

    malicious_title = '  =HYPERLINK("https://example.invalid","Open")'
    task = client.post(
        "/v1/tasks",
        headers=auth(),
        json={"title": malicious_title},
    )
    assert task.status_code == 201, task.text
    task_id = task.json()["id"]

    malicious_actor = chr(9) + "@SUM(1,1)"
    event = client.post(
        f"/v1/tasks/{task_id}/events",
        headers=auth(),
        json={
            "event_type": "agent.started",
            "actor_type": "agent",
            "actor_id": malicious_actor,
            "payload": {},
        },
    )
    assert event.status_code == 200, event.text

    csv_response = client.get(
        "/v1/admin/audit/export?format=csv",
        headers=auth("admin-token"),
    )
    assert csv_response.status_code == 200, csv_response.text
    rows = list(csv.DictReader(io.StringIO(csv_response.text)))
    task_row = next(row for row in rows if row["task_id"] == task_id and row["sequence"] == "2")

    # Spreadsheet-dangerous values are prefixed in the CSV, preserving
    # their original contents while forcing spreadsheet text interpretation.
    assert task_row["task_title"] == "'" + malicious_title
    assert task_row["actor_id"] == "'" + malicious_actor

    # JSON remains a faithful machine-readable export; stored data is untouched.
    json_response = client.get("/v1/admin/audit/export", headers=auth("admin-token"))
    assert json_response.status_code == 200, json_response.text
    json_row = next(
        row for row in json_response.json()["records"]
        if row["record_type"] == "task_event" and row["task_id"] == task_id and row["sequence"] == 2
    )
    assert json_row["task_title"] == malicious_title
    assert json_row["actor_id"] == malicious_actor


def test_dashboard_summary_is_tenant_scoped_and_bounded(client):
    task = client.post("/v1/tasks", headers=auth(), json={"title": "Tenant A task"})
    assert task.status_code == 201
    task_id = task.json()["id"]
    event = client.post(
        f"/v1/tasks/{task_id}/events",
        headers=auth(),
        json={"event_type": "agent.started", "actor_type": "agent", "actor_id": "worker-1"},
    )
    assert event.status_code == 200

    other_task = client.post(
        "/v1/tasks", headers=auth("other-token"), json={"title": "Tenant B private task"}
    )
    assert other_task.status_code == 201

    summary = client.get("/v1/dashboard/summary?limit=10", headers=auth())
    assert summary.status_code == 200, summary.text
    data = summary.json()
    assert data["task_count"] == 1
    assert data["event_count"] == 2
    assert data["agent_count"] == 1
    assert data["tasks"][0]["title"] == "Tenant A task"
    assert all(item["task_title"] != "Tenant B private task" for item in data["activity"])

    other_summary = client.get("/v1/dashboard/summary", headers=auth("other-token"))
    assert other_summary.status_code == 200
    assert other_summary.json()["task_count"] == 1


def test_dashboard_outcome_counts_include_events_outside_recent_activity_limit(client):
    old_task = client.post("/v1/tasks", headers=auth(), json={"title": "Older verified task"})
    assert old_task.status_code == 201
    verified = client.post(
        f"/v1/tasks/{old_task.json()['id']}/events",
        headers=auth("verify-token"),
        json={
            "event_type": "outcome.verified",
            "actor_type": "system",
            "actor_id": "verifier",
            "payload": {"verification": "artifact_exists"},
            "evidence": [{
                "source_uri": "artifact://reports/final.pdf",
                "sha256": "a" * 64,
                "claim": "Final report exists",
            }],
        },
    )
    assert verified.status_code == 200, verified.text

    newer_task = client.post("/v1/tasks", headers=auth(), json={"title": "Newest task"})
    assert newer_task.status_code == 201

    summary = client.get("/v1/dashboard/summary?limit=1", headers=auth())
    assert summary.status_code == 200, summary.text
    data = summary.json()
    assert len(data["activity"]) == 1
    assert data["activity"][0]["task_title"] == "Newest task"
    assert data["outcome_counts"] == {"reported": 0, "verified": 1, "failed": 0}


def test_dashboard_page_is_served_without_external_assets(client):
    response = client.get("/dashboard")
    assert response.status_code == 200
    assert "AgenTrellis IQ" in response.text
    assert "localStorage" not in response.text
    assert "sessionStorage" not in response.text
    assert "textContent" in response.text
