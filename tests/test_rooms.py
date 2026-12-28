import pytest
from test_api import auth

pytest_plugins = ["test_api"]


@pytest.fixture
def rooms(client):
    admin = auth("admin-token")
    assert (
        client.post(
            "/v1/admin/organization", headers=admin, json={"name": "Company", "slug": "company"}
        ).status_code
        == 201
    )
    keys = []
    for slug in ("east", "west"):
        room = client.post(
            "/v1/admin/workspaces",
            headers=admin,
            json={"name": slug, "slug": slug, "project_goal": f"Build {slug}"},
        ).json()
        key = client.post(
            "/v1/admin/api-keys", headers=admin, json={"name": "worker", "workspace_id": room["id"]}
        ).json()
        keys.append(auth(key["token"]))
    return keys


def test_overview(client, rooms):
    east, west = rooms
    client.post("/v1/tasks", headers=east, json={"title": "Design"})
    data = client.get("/v1/room", headers=east).json()
    assert data["goal"] == "Build east"
    assert data["tasks"][0]["title"] == "Design"
    assert client.get("/v1/room", headers=west).json()["tasks"] == []
    assert client.get("/v1/room", headers=auth()).status_code == 404
    assert client.get("/v1/room").status_code == 401


def task(client, key):
    return client.post("/v1/tasks", headers=key, json={"title": "Example"}).json()["id"]


def emit(client, key, tid, kind, actor="worker", payload=None, **kwargs):
    return client.post(
        f"/v1/tasks/{tid}/events",
        headers=key,
        json={
            "actor_id": actor,
            "actor_type": "agent",
            "event_type": kind,
            "payload": payload or {},
            **kwargs,
        },
    )


def test_handoff(client, rooms):
    east, west = rooms
    tid = task(client, east)
    room_id = client.get("/v1/room", headers=east).json()["id"]
    reader = auth(
        client.post(
            "/v1/admin/api-keys",
            headers=auth("admin-token"),
            json={"name": "reader", "workspace_id": room_id},
        ).json()["token"]
    )
    note = {"kind": "decision", "topic": "db", "text": "Use SQLite"}
    for _ in range(2):
        assert (
            emit(
                client, east, tid, "memory.recorded", payload=note, idempotency_key="same"
            ).status_code
            == 200
        )
    assert (
        emit(client, east, tid, "memory.recorded", payload={**note, "secret": True}).status_code
        == 422
    )
    notes = client.get("/v1/room/memory?topic=db", headers=reader).json()["notes"]
    assert len(notes) == 1 and notes[0]["note"] == note and notes[0]["source_task"] == tid
    assert client.get("/v1/room/memory?topic=other", headers=reader).json()["notes"] == []
    assert client.get("/v1/room/memory", headers=west).json()["notes"] == []
    assert emit(client, west, tid, "memory.recorded", payload=note).status_code == 404


@pytest.mark.parametrize("suffix", ["", "/events", "/integrity"])
def test_direct_access(client, rooms, suffix):
    east, west = rooms
    tid = task(client, east)
    assert client.get(f"/v1/tasks/{tid}{suffix}", headers=west).status_code == 404


def test_revoke_and_legacy(client, rooms):
    room_id = client.get("/v1/room", headers=rooms[0]).json()["id"]
    admin = auth("admin-token")
    key = client.post(
        "/v1/admin/api-keys", headers=admin, json={"name": "temp", "workspace_id": room_id}
    ).json()
    assert client.delete("/v1/admin/api-keys/" + key["id"], headers=admin).status_code == 200
    assert client.get("/v1/room/memory", headers=auth(key["token"])).status_code == 401
    assert (
        emit(
            client,
            auth(),
            task(client, auth()),
            "memory.recorded",
            payload={"kind": "lesson", "topic": "db", "text": "check"},
        ).status_code
        == 409
    )


def test_mcp_pin(monkeypatch):
    from agentrellis import mcp_server

    monkeypatch.setenv("AGENTRELLIS_ROOM_ID", "expected")
    monkeypatch.setenv("AGENTRELLIS_API_KEY", "wrong-room")
    monkeypatch.setattr(mcp_server.AgenTrellisClient, "room", lambda self: {"id": "other"})
    with pytest.raises(RuntimeError, match="does not match"):
        mcp_server.recall()


def test_scores(client, rooms):
    east, west = rooms
    for result in ["task.failed", "outcome.reported"]:
        tid = task(client, east)
        emit(client, east, tid, "agent.started")
        emit(client, east, tid, "tool.failed", payload={"cost_usd_micros": 30})
        emit(client, east, tid, result)
    row = client.get("/v1/room/scores", headers=east).json()["agents"][0]
    assert row["open"] == 1 and row["failed"] == 1 and row["verified"] == 0
    assert row["reported_cost_micros"] == 60 and row["tool_success_pct"] == 0
    assert client.get("/v1/room/scores", headers=west).json()["agents"] == []


def test_warning(client, rooms):
    east, west = rooms
    tid = task(client, east)
    emit(client, east, tid, "tool.failed", payload={"topic": "db", "private": "hidden"})
    emit(
        client,
        east,
        tid,
        "memory.recorded",
        payload={"kind": "lesson", "topic": "db", "text": "Back up first"},
    )
    url = "/v1/room/warnings?topic=db"
    result = client.get(url, headers=east)
    assert result.json()["prior_failures"] == 1 and "hidden" not in result.text
    assert result.json()["lessons"][0]["text"] == "Back up first"
    assert not client.get(url, headers=west).json()["review_before_start"]


def test_conflicts(client, rooms):
    east, west = rooms
    tid = task(client, east)

    def note(actor, kind, value):
        emit(
            client,
            east,
            tid,
            "memory.recorded",
            actor,
            {"kind": kind, "topic": "db", "text": value},
        )

    for actor in ["a", "b"]:
        note(actor, "claim", "working")
        note(actor, "decision", actor)
    url = "/v1/room/conflicts?topic=db"
    data = client.get(url, headers=east).json()
    assert data["overlap"] and data["different_decisions"]
    note("b", "release", "done")
    note("b", "decision", "a")
    data = client.get(url, headers=east).json()
    assert not data["overlap"] and not data["different_decisions"]
    assert not client.get(url, headers=west).json()["decisions"]


def test_replay(client, rooms):
    from agentrellis.models import TaskEvent

    east, west = rooms
    tid = task(client, east)
    emit(client, east, tid, "agent.started", payload={"private": "hidden"})
    emit(client, east, tid, "approval.requested")
    url = "/v1/room/replay/" + tid
    assert client.get(url + "?through=2", headers=east).json()["status"] == "running"
    result = client.get(url, headers=east)
    assert result.json()["status"] == "waiting_approval" and "hidden" not in result.text
    assert client.get(url, headers=west).status_code == 404
    with client.testing_session() as db:
        db.query(TaskEvent).filter_by(task_id=tid, sequence=2).update({"actor_id": "changed"})
        db.commit()
    assert client.get(url, headers=east).status_code == 409


def test_routing(client, rooms):
    east, west = rooms
    room_id = client.get("/v1/room", headers=east).json()["id"]
    verifier = auth(
        client.post(
            "/v1/admin/api-keys",
            headers=auth("admin-token"),
            json={"name": "verify", "role": "verifier", "workspace_id": room_id},
        ).json()["token"]
    )
    url = "/v1/room/route?skill=sql"
    for n in range(3):
        assert client.get(url, headers=east).json()["recommendation"] is None
        tid = task(client, east)
        emit(client, east, tid, "agent.started", "A", {"skill": "sql"})
        assert (
            emit(
                client,
                verifier,
                tid,
                "outcome.verified",
                "checker",
                evidence=[{"source_uri": "test:1", "claim": "Passed"}],
            ).status_code
            == 200
        )
    assert client.get(url, headers=east).json()["recommendation"] == "A"
    assert client.get(url, headers=west).json()["recommendation"] is None
    assert client.get(url + "ite", headers=east).json()["recommendation"] is None


def test_directory(client, rooms, monkeypatch):
    import json

    east, west = rooms
    entry = dict(
        slug="build",
        name="Build",
        version="1.0.0",
        state_field="result",
        mapping={"ok": "outcome.reported"},
    )
    monkeypatch.setenv("AGENTRELLIS_CONNECTORS", json.dumps([entry]))
    url = "/v1/room/connectors"
    assert client.get(url, headers=east).json()[-1]["slug"] == "build"
    target = url + "/build/" + task(client, east)
    data = {"delivery_id": "1", "data": {"result": "ok", "secret": "hidden"}}
    assert client.post(target, headers=west, json=data).status_code == 404
    assert client.post(target, headers=east, json=data).json()["event_type"] == "outcome.reported"
    assert client.post(target, headers=east, json=data).json()["duplicate"]
    entry["mapping"]["ok"] = "outcome.verified"
    monkeypatch.setenv("AGENTRELLIS_CONNECTORS", json.dumps([entry]))
    assert client.post(target, headers=east, json=data).status_code == 503


def test_mcp_connected_to_api(client, rooms, monkeypatch):
    from agentrellis import mcp_server
    from agentrellis.client import AgenTrellisClient

    east, west = rooms
    tid = task(client, east)

    def request(self, method, path, body=None):
        result = client.request(method, path, headers=auth(self.api_key), json=body)
        result.raise_for_status()
        return result.json()

    monkeypatch.setattr(AgenTrellisClient, "_request", request)
    monkeypatch.setenv("AGENTRELLIS_API_KEY", east["Authorization"].split()[1])
    monkeypatch.setenv("AGENTRELLIS_ROOM_ID", client.get("/v1/room", headers=east).json()["id"])
    mcp_server.remember(tid, "agent", "lesson", "db/v2", "Check backup", "note-1")
    assert mcp_server.recall("db/v2")["notes"][0]["source_task"] == tid
    assert mcp_server.preflight("db/v2", "sql")["warnings"]["review_before_start"]
    assert mcp_server.replay_task(tid)["through"] == 2


def test_dashboard_room_assets(client):
    import re

    first = client.get("/dashboard")
    second = client.get("/dashboard")
    assert first.headers["cache-control"] == "no-store"
    nonce = re.search(r'<script nonce="([^"]+)"', first.text).group(1)
    assert nonce not in second.text
    assert f"script-src 'nonce-{nonce}'" in first.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in first.headers["content-security-policy"]
    assert "innerHTML" not in first.text
    assert "room/replay/" in first.text and "room/memory?" in first.text
    assert "room/scores" in first.text and "Explore sample room" in first.text


def test_viewer_key(client, rooms):
    east, west = rooms
    tid = task(client, east)
    room_id = client.get("/v1/room", headers=east).json()["id"]
    admin = auth("admin-token")
    key = client.post(
        "/v1/admin/api-keys",
        headers=admin,
        json={"name": "Viewer", "workspace_id": room_id, "role": "viewer"},
    )
    assert key.status_code == 201
    viewer = auth(key.json()["token"])
    for path in [
        "/v1/room",
        "/v1/room/memory",
        "/v1/room/scores",
        "/v1/dashboard/summary",
        f"/v1/tasks/{tid}",
        f"/v1/room/replay/{tid}",
    ]:
        assert client.get(path, headers=viewer).status_code == 200, path
    for path, body in [
        ("/v1/tasks", {"title": "Forbidden"}),
        ("/v1/traces", {}),
        (f"/v1/integrations/a2a/tasks/{tid}/updates", {}),
        (f"/v1/room/connectors/build/{tid}", {"delivery_id": "1", "data": {}}),
    ]:
        assert client.post(path, headers=viewer, json=body).status_code == 403, path
    assert emit(client, viewer, tid, "agent.started").status_code == 401
    assert client.get("/v1/tasks/" + task(client, west), headers=viewer).status_code == 404
    assert client.delete("/v1/admin/api-keys/" + key.json()["id"], headers=admin).status_code == 200
    assert client.get("/v1/room", headers=viewer).status_code == 401


def test_governed_plan(client, rooms):
    east, west = rooms
    tid = task(client, east)
    room_id = client.get("/v1/room", headers=east).json()["id"]
    url = f"/v1/room/plans/{tid}"
    plan = {
        "goal": "Release",
        "steps": [{"id": "test", "action": "Check build", "acceptance": "Tests pass"}],
    }
    bad = {**plan, "steps": [{**plan["steps"][0], "depends_on": ["unknown"]}]}
    assert client.post(url, headers=east, json=bad).status_code == 422
    proposal = client.post(url, headers=east, json=plan)
    assert proposal.status_code == 200, proposal.text
    digest = proposal.json()["plan_hash"]
    assert client.get(url, headers=west).status_code == 404
    assert client.post(url, headers=east, json=plan).json() == proposal.json()
    assert not client.get(url, headers=east).json()["approved"]
    assert emit(client, east, tid, "agent.started").status_code == 409
    assert emit(client, east, tid, "approval.granted").status_code == 409
    assert (
        emit(client, east, tid, "plan.approved", payload={"plan_hash": digest}).status_code == 409
    )
    path = f"/v1/admin/workspaces/{room_id}/plans/{tid}/approve"
    assert client.post(path, headers=east, json={"plan_hash": digest}).status_code == 401
    assert (
        client.post(path, headers=auth("other-admin-token"), json={"plan_hash": digest}).status_code
        == 404
    )
    assert (
        client.post(path, headers=auth("admin-token"), json={"plan_hash": "0" * 64}).status_code
        == 409
    )
    response = client.post(path, headers=auth("admin-token"), json={"plan_hash": digest})
    assert response.status_code == 200, response.text
    assert (
        client.post(path, headers=auth("admin-token"), json={"plan_hash": digest}).json()
        == response.json()
    )
    assert client.get(url, headers=east).json()["approved"]
    assert emit(client, east, tid, "agent.started").status_code == 200
    assert (
        client.get(f"/v1/room/replay/{tid}?through=2", headers=east).json()["status"]
        == "waiting_approval"
    )
    assert client.get(f"/v1/tasks/{tid}/integrity", headers=east).json()["valid"]


def test_paginated_history_and_partial_capsule(client, rooms):
    from agentrellis.context import build_context_capsule

    east, _ = rooms
    tid = task(client, east)
    emit(client, east, tid, "agent.started")
    url = f"/v1/tasks/{tid}/events"
    assert client.get(url + "?limit=1", headers=east).json()[0]["sequence"] == 1
    assert client.get(url + "?after=1", headers=east).json()[0]["sequence"] == 2
    verified = {"sequence": 1, "event_type": "outcome.verified"}
    for integrity in [{"valid": False, "event_count": 1}, {"valid": True, "event_count": 2}]:
        assert not build_context_capsule({}, [verified], integrity)["outcome"][
            "independently_verified"
        ]
