# AgenTrellis IQ

**An evidence-first work ledger for AI agents.** AgenTrellis records task identity, agent handoffs, tool outcomes, artifacts, approvals and verified completion across independent AI systems.

> Status: early MVP / developer preview. Not production-certified. Security review, live PostgreSQL validation, load tests and connector conformance remain before sensitive production use.

## Why this exists

Agent teams span runtimes, models, tools and vendors. Their execution records are fragmented across provider dashboards, logs and workflow systems. AgenTrellis explores a neutral, self-hostable operational record connecting task identity, agent handoffs, tool activity, artifacts, approvals and outcome evidence.

AgenTrellis is not an agent runtime, orchestrator, model gateway or generic prompt-observability dashboard. It complements MCP, A2A and OpenTelemetry by receiving normalized lifecycle events. Its differentiation hypothesis is a durable cross-runtime task record with explicit evidence and a separate verification authority. That hypothesis still needs customer validation.

## Current MVP capabilities

- Tenant-scoped bearer-token authentication and task isolation.
- Append-only task event history with per-task SHA-256 hash chaining.
- Versioned event envelopes and typed evidence references.
- Idempotency keys and terminal task-state enforcement.
- Separate verifier credentials; verified outcomes require evidence.
- Integrity verification endpoint.
- Request-body size enforcement, including requests without Content-Length.
- OTLP/HTTP JSON trace ingestion at `POST /v1/traces`, with tenant checks and atomic batch commits.
- Optional MCP stdio server for task creation, event append, task/event reads and hash-chain checks. MCP credentials cannot verify outcomes.
- Conservative A2A task-state mapping helper; remote completion remains reported, not verified.
- SQLite development, PostgreSQL configuration, Docker Compose and Alembic migration scaffold.
- Standard-library Python SDK and automated tests.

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

Open http://localhost:8000/docs.

## OTLP ingestion

Send OTLP/HTTP JSON trace payloads to `POST /v1/traces` using a normal tenant API key. Spans must carry `agentrellis.task.id` and `agentrellis.event.type` attributes. Unmarked spans are ignored. This is not a protobuf/gRPC receiver. See [integration guidance](docs/integrations.md).

## MCP server

Install the optional extra with `pip install 'agentrellis-iq[mcp]'`, set `AGENTRELLIS_URL` and `AGENTRELLIS_API_KEY`, then run `agentrellis-mcp`. Configure your MCP host to launch it over stdio. Store credentials in a secret manager; do not commit them. See [integration guidance](docs/integrations.md).

## A2A mapping helper

`agentrellis.a2a.translate_a2a_task_update` maps selected A2A task states after an adapter correlates the remote task to a local AgenTrellis task. It is a mapping helper, not a full A2A transport implementation. Remote `completed` becomes `outcome.reported`, never `outcome.verified`.

## Event vocabulary

`task.created`, `agent.started`, `agent.handoff`, `tool.started`, `tool.succeeded`, `tool.failed`, `artifact.created`, `approval.requested`, `approval.granted`, `outcome.reported`, `outcome.verified`, `task.failed`, `task.cancelled`.

Only a token configured in `AGENTRELLIS_VERIFIER_KEYS` can emit `outcome.verified`. Verifier keys are restricted to that event type and cannot create tasks or read tenant data.

## API surface

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health/live` | Liveness |
| GET | `/health/ready` | Database readiness |
| POST | `/v1/tasks` | Create task |
| GET | `/v1/tasks` | List tenant tasks |
| GET | `/v1/tasks/{id}` | Read task |
| POST | `/v1/tasks/{id}/events` | Append event |
| GET | `/v1/tasks/{id}/events` | Read ordered history |
| GET | `/v1/tasks/{id}/integrity` | Verify hash chain |
| POST | `/v1/traces` | Ingest OTLP/HTTP JSON |

## Roadmap

- [x] Tenant-scoped task ledger, append-only events, hash-chain verification and idempotency.
- [x] Evidence references and least-privilege verifier credentials.
- [x] OTLP/HTTP JSON ingestion endpoint.
- [x] Optional MCP server.
- [x] Conservative A2A task-state mapping helper.
- [ ] Native A2A transport and OpenClaw/Hermes examples.
- [ ] OIDC/enterprise identity, signed event envelopes and key rotation.
- [ ] Rate limiting, quotas, audit export and external immutable anchoring.
- [ ] Live PostgreSQL, Docker, load, chaos and independent security validation.
- [ ] Operational dashboard and end-to-end demo.

## Security and production boundary

Use high-entropy credentials, TLS, secret management and PostgreSQL for multi-worker deployments. Do not put prompts, secrets, access tokens or raw PII in event payloads. Bearer-token mapping is bootstrap authentication, not enterprise IAM. Hash chaining detects modifications when checked but does not stop a privileged database operator from rewriting the full chain; stronger guarantees require externally anchored signed chain heads.

This is an early developer preview, not a production-certified governance or compliance product. PostgreSQL and Docker deployment have not yet been live-validated. Do not use it as the sole audit control for sensitive workloads.

## License

Apache-2.0. See [LICENSE](LICENSE).
