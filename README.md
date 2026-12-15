# AgenTrellis IQ

**An evidence-first operational ledger for AI-agent work across independent runtimes.**

AgenTrellis records task identity, agent handoffs, tool outcomes, artifacts, approvals and verified completion in a portable, self-hostable event history.

> **Status:** early MVP / developer preview. Not production-certified. Native protocol coverage, enterprise identity, security review and live production validation remain outstanding.

> **Repository publication note:** the complete source tree has not yet been committed to this GitHub repository. This README documents the current local developer-preview implementation; the quickstart becomes runnable from a clone after source publication.

## Why it exists

Agent teams span runtimes, models, tools and vendors. Their execution records are fragmented across provider dashboards, logs and workflow systems. AgenTrellis explores a neutral operational record without replacing the systems that execute work.

It is not an agent runtime, orchestrator, model gateway or generic prompt-observability dashboard. It complements MCP, A2A and OpenTelemetry by receiving normalized events. Its differentiation hypothesis—a durable cross-runtime task record with explicit evidence and a separate verification authority—still needs customer validation.

## MVP capabilities

- Tenant-scoped bearer-token authentication and task isolation.
- Append-only ordered task events with per-task SHA-256 hash chaining and integrity checks.
- Versioned event envelopes, typed evidence references and idempotent ingestion.
- Separate verifier credentials; verified outcomes require evidence.
- OTLP/HTTP JSON trace ingestion at `POST /v1/traces`.
- Optional MCP stdio server for task creation, event append, task/event reads and integrity checks.
- Authenticated A2A task-update ingestion at `POST /v1/integrations/a2a/tasks/{local_task_id}/updates`.
- SQLite development, PostgreSQL configuration, Docker Compose, Alembic scaffold and Python SDK.

## Quickstart

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
export AGENTRELLIS_API_KEYS='{"local-dev-change-me":"demo-tenant"}'
export AGENTRELLIS_VERIFIER_KEYS='{"local-verifier-change-me":"demo-tenant"}'
export DATABASE_URL='sqlite:///./agentrellis.db'
alembic upgrade head
uvicorn agentrellis.main:app --reload
```

Open `http://localhost:8000/docs`.

## A2A task-update ingestion

First correlate the remote A2A task to an existing local AgenTrellis task. Then send a Task snapshot or TaskStatusUpdateEvent-like payload:

```bash
curl -X POST http://localhost:8000/v1/integrations/a2a/tasks/LOCAL_TASK_ID/updates \
  -H 'Authorization: Bearer local-dev-change-me' \
  -H 'Content-Type: application/json' \
  -d '{"taskId":"remote-task-42","contextId":"context-9","status":{"state":"completed"},"final":true}'
```

Supported state mapping:
- `submitted`, `working` → `agent.started`
- `input-required`, `auth-required` → `approval.requested`
- `completed` → `outcome.reported`
- `failed`, `rejected` → `task.failed`
- `canceled`, `cancelled` → `task.cancelled`

Retries of the same remote task/context/state are idempotent. Unknown states are rejected. Remote completion is **never** `outcome.verified`; only a separate verifier credential can verify a postcondition with evidence.

**Boundary:** this is an A2A task-update ingestion adapter, not a full A2A JSON-RPC client/server, agent-card discovery service, streaming transport or artifact-transfer implementation.

See [integration guidance](docs/integrations.md) for OTLP, MCP and A2A details.

## Security model and limitations

Use high-entropy credentials, TLS, secret management and PostgreSQL for multi-worker deployments. Do not put prompts, secrets, access tokens or raw PII in event payloads. Bearer-token mapping is bootstrap authentication, not enterprise IAM. Hash chaining detects changes when checked but does not prevent a privileged database operator from rewriting the complete chain; stronger guarantees require externally anchored signed chain heads.

Do not expose an instance publicly without rate limiting, key rotation, monitoring, backups, a security review and appropriate network controls. This is not a production-certified compliance product.

## Roadmap

- [x] Tenant-scoped ledger, append-only events, hash-chain checks and idempotency.
- [x] Evidence references and separate verifier credentials.
- [x] OTLP/HTTP JSON ingestion.
- [x] Optional MCP server.
- [x] Authenticated A2A task-update ingestion endpoint.
- [ ] Full A2A JSON-RPC transport, agent-card discovery, streaming and artifact transfer.
- [ ] Native OpenClaw/Hermes and other runtime adapters.
- [ ] OIDC/enterprise identity, organization membership and key rotation.
- [ ] Signed event envelopes, external immutable anchoring and audit export.
- [ ] Rate limits, quotas, PostgreSQL concurrency/load/chaos testing and independent security review.
- [ ] Operational dashboard, deployment automation and end-to-end public demo.

## License

Apache-2.0. See [LICENSE](LICENSE).
