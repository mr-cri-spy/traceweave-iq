from test_api import auth

pytest_plugins = ["test_api", "test_rooms"]


def test_rate_limit_is_tenant_scoped_and_shared(client, monkeypatch):
    monkeypatch.setenv("AGENTRELLIS_REQUESTS_PER_MINUTE", "2")
    monkeypatch.setattr("agentrellis.limits.clock", lambda: 120)
    assert client.get("/v1/tasks", headers=auth()).status_code == 200
    assert client.get("/v1/dashboard/summary", headers=auth()).status_code == 200
    denied = client.get("/v1/tasks", headers=auth())
    assert denied.status_code == 429 and denied.headers["retry-after"] == "60"
    assert client.get("/v1/tasks", headers=auth("other-token")).status_code == 200
    monkeypatch.setattr("agentrellis.limits.clock", lambda: 180)
    assert client.get("/v1/tasks", headers=auth()).status_code == 200


def test_rotate_key(client, rooms):
    east, west = rooms
    room = client.get("/v1/room", headers=east).json()["id"]
    admin = auth("admin-token")
    old = client.post(
        "/v1/admin/api-keys",
        headers=admin,
        json={"name": "viewer", "workspace_id": room, "role": "viewer"},
    ).json()
    path = f"/v1/admin/api-keys/{old['id']}/rotate"
    assert client.post(path, headers=auth("other-admin-token")).status_code == 404
    new = client.post(path, headers=admin)
    assert new.status_code == 200, new.text
    new = new.json()
    assert new["id"] == old["id"] and new["role"] == "viewer" and new["token"] != old["token"]
    assert client.get("/v1/room", headers=auth(old["token"])).status_code == 401
    assert client.get("/v1/room", headers=auth(new["token"])).json()["id"] == room
    assert (
        client.post("/v1/tasks", headers=auth(new["token"]), json={"title": "Denied"}).status_code
        == 403
    )
    audit = client.get("/v1/admin/audit/export", headers=admin).text
    assert "api_key.rotated" in audit and old["token"] not in audit and new["token"] not in audit
    assert client.delete(f"/v1/admin/api-keys/{old['id']}", headers=admin).status_code == 200
    assert client.post(path, headers=admin).status_code == 409


def test_oidc_viewer_is_pinned_and_read_only(client, rooms, monkeypatch, tmp_path):
    import time
    import jwt
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives import serialization

    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    path = tmp_path / "public.pem"
    path.write_bytes(
        private.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    east, west = rooms
    workspace = client.get("/v1/room", headers=east).json()["id"]
    for name, value in {
        "ISSUER": "https://issuer.example",
        "AUDIENCE": "iq",
        "KEY_FILE": str(path),
        "VIEWERS": __import__("json").dumps({"alice": workspace}),
    }.items():
        monkeypatch.setenv("AGENTRELLIS_OIDC_" + name, value)
    now = int(time.time())
    claims = {
        "iss": "https://issuer.example",
        "aud": "iq",
        "sub": "alice",
        "iat": now,
        "exp": now + 120,
        "role": "admin",
    }

    def token(**updates):
        return jwt.encode(
            {**claims, **updates}, private, algorithm="RS256", headers={"typ": "at+jwt"}
        )

    good = auth(token())
    assert client.get("/v1/tasks", headers=good).status_code == 200
    assert client.post("/v1/tasks", headers=good, json={"title": "Denied"}).status_code == 403
    assert client.get("/v1/admin/api-keys", headers=good).status_code == 401
    assert client.get("/v1/room", headers=good).json()["id"] == workspace
    from test_rooms import task

    assert client.get("/v1/tasks/" + task(client, west), headers=good).status_code == 404
    for bad in [
        token(sub="other"),
        token(aud="other"),
        token(exp=now - 1),
        token(iss="https://bad.example"),
        jwt.encode(claims, "a" * 32, algorithm="HS256", headers={"typ": "at+jwt"}),
        jwt.encode(claims, private, algorithm="RS256"),
    ]:
        assert client.get("/v1/tasks", headers=auth(bad)).status_code == 401


def test_durable_integrity_job(client, rooms):
    from agentrellis.jobs import run_once
    from test_rooms import task

    east, west = rooms
    tid = task(client, east)
    body = {"task_id": tid, "request_id": "check-1"}
    url = "/v1/room/jobs"
    result = client.post(url, headers=east, json=body)
    assert result.status_code == 202, result.text
    job = result.json()
    assert client.post(url, headers=east, json=body).json()["id"] == job["id"]
    assert client.post(url, headers=west, json=body).status_code == 404
    assert client.get(url + "/" + job["id"], headers=west).status_code == 404
    assert run_once(client.testing_session)
    assert not run_once(client.testing_session)
    done = client.get(url + "/" + job["id"], headers=east).json()
    assert done["state"] == "succeeded" and done["result"]["valid"] and done["attempts"] == 1


def test_recovery_lease_and_retry(client, rooms, monkeypatch):
    from agentrellis import jobs
    from agentrellis.models import RecoveryJob
    from test_rooms import task

    east, _ = rooms
    monkeypatch.setattr(jobs.time, "time", lambda: 100.0)
    tid = task(client, east)
    result = client.post(
        "/v1/room/jobs", headers=east, json={"task_id": tid, "request_id": "lease"}
    )
    jid = result.json()["id"]
    # A worker disappeared after claiming attempt 1.
    with client.testing_session() as db:
        job = db.get(RecoveryJob, jid)
        job.state = "running"
        job.lease_id = "old"
        job.attempts = 1
        job.available_at = 101
        db.commit()
    assert not jobs.run_once(client.testing_session, now=100)

    def fail(*args):
        raise RuntimeError("private")

    monkeypatch.setattr(jobs, "verify_task_chain", fail)
    assert jobs.run_once(client.testing_session, now=101)
    assert not jobs.run_once(client.testing_session, now=102)
    assert jobs.run_once(client.testing_session, now=105)
    done = client.get("/v1/room/jobs/" + jid, headers=east).json()
    assert done["state"] == "failed" and done["attempts"] == 3 and "private" not in str(done)


def test_structured_conflict(client, rooms):
    from test_rooms import task, emit

    east, west = rooms
    tid = task(client, east)

    def note(actor, text, choice):
        return emit(
            client,
            east,
            tid,
            "memory.recorded",
            actor=actor,
            payload={
                "kind": "decision",
                "topic": "database",
                "text": text,
                "decision_key": "storage.engine",
                "choice": choice,
            },
        )

    assert note("one", "Pick PostgreSQL", "postgres").status_code == 200
    assert note("two", "Use PG", "postgres").status_code == 200
    url = "/v1/room/conflicts?topic=database"
    assert not client.get(url, headers=east).json()["structured_conflicts"]
    assert note("two", "Use SQLite", "sqlite").status_code == 200
    result = client.get(url, headers=east).json()["structured_conflicts"]
    assert result[0]["choices"] == ["postgres", "sqlite"] and len(result[0]["sources"]) == 2
    assert not client.get(url, headers=west).json()["structured_conflicts"]


def test_public_preview_build():
    import runpy
    from pathlib import Path

    template = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/build_preview.py"))
    html = template["build"]()
    assert "connect-src 'none'" in html and "form-action 'none'" in html
    assert '<form id="auth" hidden inert>' in html and 'type="password" disabled' in html
    assert "fetch(" not in html and "Public sample only" in html


def test_public_connector_templates():
    from pathlib import Path
    from pydantic import TypeAdapter
    from agentrellis.connectors import Manifest, BUILTINS

    path = Path(__file__).resolve().parents[1] / "connectors/catalog.json"
    entries = TypeAdapter(list[Manifest]).validate_json(path.read_text())
    names = [entry.slug for entry in entries] + [item["slug"] for item in BUILTINS]
    assert len(names) == len(set(names))
