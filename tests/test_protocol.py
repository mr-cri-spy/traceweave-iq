"""Real MCP protocol and HTTP process acceptance, with disposable synthetic data."""

from __future__ import annotations

import asyncio
import os
import secrets
import socket
import subprocess
import sys
import time

import httpx
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def test_live_mcp_project_workflow(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    admin_key = secrets.token_urlsafe(32)
    env = {
        **os.environ,
        "AGENTRELLIS_API_KEYS": "{}",
        "AGENTRELLIS_VERIFIER_KEYS": "{}",
        "AGENTRELLIS_ADMIN_KEYS": __import__("json").dumps({admin_key: "pilot"}),
        "DATABASE_URL": f"sqlite:///{tmp_path / 'pilot.db'}",
    }
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"], env=env, check=True, timeout=30
    )

    def request(method, path, key, body=None):
        result = httpx.request(
            method,
            url + path,
            headers={"Authorization": f"Bearer {key}"},
            json=body,
            trust_env=False,
            timeout=5,
        )
        result.raise_for_status()
        return result.json()

    def admin(path, body):
        return request("POST", "/v1/admin/" + path, admin_key, body)

    async def agent_session(key, room, task=None):
        agent_env = dict(
            env, AGENTRELLIS_URL=url, AGENTRELLIS_API_KEY=key, AGENTRELLIS_ROOM_ID=room
        )
        for name in (
            "AGENTRELLIS_API_KEYS",
            "AGENTRELLIS_VERIFIER_KEYS",
            "AGENTRELLIS_ADMIN_KEYS",
            "DATABASE_URL",
        ):
            agent_env.pop(name)
        async with stdio_client(
            StdioServerParameters(
                command=sys.executable, args=["-m", "agentrellis.mcp_server"], env=agent_env
            )
        ) as (reader, writer):
            async with ClientSession(reader, writer) as session:
                await session.initialize()

                async def call(name, **args):
                    answer = await session.call_tool(name, args)
                    assert not answer.isError, answer.content
                    return answer.structuredContent

                assert (await call("project_room"))["id"] == room
                if task is None:
                    task = (await call("create_task", title="Package smoke test"))["id"]
                    plan = await call(
                        "propose_plan",
                        task_id=task,
                        goal="Prove handoff",
                        steps=[
                            {"id": "check", "action": "Check wheel", "acceptance": "Smoke passes"}
                        ],
                    )
                    assert not (await call("get_plan", task_id=task))["approved"]
                    admin(
                        f"workspaces/{room}/plans/{task}/approve", {"plan_hash": plan["plan_hash"]}
                    )
                    assert (await call("get_plan", task_id=task))["approved"]
                    await call(
                        "remember",
                        task_id=task,
                        actor_id="builder",
                        kind="handoff",
                        topic="pilot",
                        text="Plan approved",
                        idempotency_key="pilot-note",
                    )
                    return task

                assert (await call("recall", topic="pilot"))["notes"][0]["source_task"] == task
                assert (await call("get_plan", task_id=task))["approved"]
                assert (await call("replay_task", task_id=task))["through"] == 4
                assert (await session.call_tool("create_task", {"title": "Forbidden"})).isError
                return task

    with (tmp_path / "server.log").open("w+") as log:
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "agentrellis.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            env=env,
            stdout=log,
            stderr=log,
        )
        try:
            for _ in range(100):
                if server.poll() is not None:
                    break
                try:
                    if httpx.get(url + "/health/ready", trust_env=False, timeout=1).is_success:
                        break
                except httpx.RequestError:
                    pass
                time.sleep(0.1)
            else:
                raise AssertionError("Server did not become ready")
            assert server.poll() is None
            admin("organization", {"name": "Pilot", "slug": "pilot"})
            room = admin(
                "workspaces", {"name": "Pilot", "slug": "pilot", "project_goal": "Validate MCP"}
            )["id"]
            keys = [
                admin("api-keys", {"name": role, "role": role, "workspace_id": room})["token"]
                for role in ("api", "viewer")
            ]
            task = asyncio.run(asyncio.wait_for(agent_session(keys[0], room), timeout=30))
            asyncio.run(asyncio.wait_for(agent_session(keys[1], room, task), timeout=30))
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
