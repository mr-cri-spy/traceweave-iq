# AgenTrellis IQ

**An evidence-first work ledger for AI agents.** AgenTrellis records task identity, agent handoffs, tool outcomes, artifacts, approvals and verified completion across independent AI systems.

> Status: early MVP / developer preview. Not yet production-certified. The API and event model are intentionally small; security review, migrations, load tests and connector conformance are still required before handling sensitive production workloads.

## Why this exists

Agent teams increasingly span several runtimes, models, tools and vendors. Their execution records are often fragmented across provider dashboards, logs and workflow systems. AgenTrellis explores a neutral interoperability layer: a portable, self-hostable operational record that connects task identity, agent handoffs, tool activity, artifacts, approvals and outcome evidence across those boundaries.

AgenTrellis is not an agent runtime, orchestrator, model gateway or generic prompt-observability dashboard. It does not replace MCP, A2A or OpenTelemetry; it is designed to receive normalized events from systems that use them. Its differentiating hypothesis is that teams need a durable cross-runtime task record with explicit evidence and a separate verification authority. That hypothesis still needs validation with real users.

## Current MVP capabilities

See [project rooms](docs/project-rooms.md) for scoped memory, preflight checks, replay, routing, connectors and retry policies.

- Tenant-scoped bearer-token authentication, with bootstrap credentials and database-backed revocable API/verifier keys.
- Organization and workspace administration with workspace-scoped credentials and membership role records.
- Task creation and tenant-isolated retrieval.
- Append-only task event history.
- Per-task SHA-256 hash chaining for tamper-evidence, including typed evidence references.
- Versioned event envelopes (`schema_version: v1`) and evidence references with optional content digests.
- Separate verifier credentials; verified outcomes must carry evidence.
- Idempotency keys for safe event retries.
- Explicit distinction between reported work and `outcome.verified`.
- Terminal task-state enforcement.
- Integrity verification endpoint.
- Tenant-scoped administrative audit export (JSON/CSV) and stored-chain verification; remote evidence bytes are not fetched or authenticated.
- Tenant-scoped browser dashboard with a summary API and bounded recent task/activity lists.
- SQLite local development and PostgreSQL deployment configuration.
- Docker Compose, Alembic migration scaffold, tests and OpenAPI docs.

## Add AgenTrellis to an existing agent

AgenTrellis is meant to plug into agents people already use. The repository includes a portable Agent Skill at [`skills/agentrellis/SKILL.md`](skills/agentrellis/SKILL.md), an optional MCP server, and a cross-agent context capsule. No model vendor or agent framework needs to be replaced.

Install and run the MCP connector in the environment used by your MCP host:

```bash
pip install "agentrellis-iq[mcp]"
AGENTRELLIS_URL="https://your-agentrellis-host" \
AGENTRELLIS_API_KEY="your-tenant-agent-key" \
agentrellis-mcp
```

See [`docs/agent-integration-guide.md`](docs/agent-integration-guide.md) for client configuration and the handoff workflow. The `get_task_context` MCP tool returns a portable timeline and integrity result; event payloads are excluded by default. The product direction for multi-agent project rooms, permission-aware knowledge and a community connector ecosystem is documented in [`docs/product-vision.md`](docs/product-vision.md). A runnable two-agent ledger handoff example is in [`examples/multi_agent_handoff.py`](examples/multi_agent_handoff.py).

## Quickstart (local)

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

Open <http://localhost:8000/docs>.

Create a task:

```bash
curl -X POST http://localhost:8000/v1/tasks \
  -H 'Authorization: Bearer local-dev-change-me' \
  -H 'Content-Type: application/json' \
  -d '{"title":"Research and prepare a comparison"}'
```

Append a handoff:

```bash
curl -X POST http://localhost:8000/v1/tasks/TASK_ID/events \
  -H 'Authorization: Bearer local-dev-change-me' \
  -H 'Content-Type: application/json' \
  -d '{"event_type":"agent.handoff","actor_type":"agent","actor_id":"grok","payload":{"to":"hermes"},"idempotency_key":"handoff-001"}'
```

Record independently verified completion (use the separate verifier credential):

```bash
curl -X POST http://localhost:8000/v1/tasks/TASK_ID/events \
  -H 'Authorization: Bearer local-verifier-change-me' \
  -H 'Content-Type: application/json' \
  -d '{"event_type":"outcome.verified","actor_type":"system","actor_id":"verifier","payload":{"check":"artifact_exists"},"evidence":[{"source_uri":"https://example.invalid/artifact","claim":"Replace with a real, independently checked artifact reference"}]}'
```

Verify the event chain:

```bash
curl http://localhost:8000/v1/tasks/TASK_ID/integrity \
  -H 'Authorization: Bearer local-dev-change-me'
```

## Docker Compose (PostgreSQL)

```bash
cp .env.example .env
# Edit .env: set a long random token and POSTGRES_PASSWORD.
docker compose up --build
```

For this compose configuration, `.env` must include:
- `AGENTRELLIS_API_KEYS` as a JSON object mapping normal API tokens to tenant IDs.
- `AGENTRELLIS_VERIFIER_KEYS` as a JSON object mapping trusted verifier tokens to tenant IDs.
- `AGENTRELLIS_ADMIN_KEYS` as a JSON object mapping out-of-band tenant administrator tokens to tenant IDs. Keep these bootstrap credentials in a secret manager; they are not normal API credentials.
- `POSTGRES_PASSWORD` as a strong database password.

## API surface

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/health/live` | Process liveness |
| GET | `/health/ready` | Database readiness |
| POST | `/v1/admin/api-keys` | Create a tenant-scoped API or verifier key (admin only) |
| GET | `/v1/admin/api-keys` | List key metadata (never returns secrets) |
| DELETE | `/v1/admin/api-keys/{id}` | Revoke a key immediately |
| POST/GET | `/v1/admin/organization` | Create/read the administrator's organization |
| POST/GET | `/v1/admin/workspaces` | Create/list organization workspaces |
| POST/GET/DELETE | `/v1/admin/workspaces/{id}/members` | Manage workspace member role records |
| POST | `/v1/tasks` | Create a task |
| POST | `/v1/traces` | Ingest OTLP/HTTP JSON trace batches |
| POST | `/v1/integrations/a2a/tasks/{id}/updates` | Ingest correlated A2A task updates |
| GET | `/v1/tasks` | List tenant tasks |
| GET | `/v1/tasks/{id}` | Read task |
| POST | `/v1/tasks/{id}/events` | Append event |
| GET | `/v1/tasks/{id}/events` | Read ordered event history |
| GET | `/v1/tasks/{id}/integrity` | Verify hash chain |
| GET | `/v1/admin/audit/export` | Export tenant audit and event integrity metadata (JSON/CSV) |
| GET | `/v1/admin/audit/verification` | Verify stored task event chains across tenant/workspace scope |
| GET | `/v1/dashboard/summary` | Tenant-scoped operational metrics and bounded recent activity |
| GET | `/dashboard` | Browser dashboard (API key remains in page memory only) |

## A2A task-update ingestion

AgenTrellis accepts correlated A2A Task snapshots and `TaskStatusUpdateEvent`-like payloads at `POST /v1/integrations/a2a/tasks/{local_task_id}/updates`. The caller maps the remote task to an existing local task first. Supported states map to the ledger conservatively; remote `completed` becomes `outcome.reported`, never `outcome.verified`. Retries of the same remote task/context/state are idempotent. See [integration guidance](docs/integrations.md) for a curl example and supported state mapping.

This is an A2A task-update ingestion adapter, not a full A2A JSON-RPC client/server, agent-card discovery service, streaming transport or artifact-transfer implementation.

## Event vocabulary

`task.created`, `agent.started`, `agent.handoff`, `tool.started`, `tool.succeeded`, `tool.failed`, `artifact.created`, `approval.requested`, `approval.granted`, `outcome.reported`, `outcome.verified`, `task.failed`, `task.cancelled`.

An agent reporting success is not equivalent to a verified outcome. Only a token configured in `AGENTRELLIS_VERIFIER_KEYS` can emit `outcome.verified`. Verifier keys are restricted to that single event type and do not grant normal task or tenant API access.

## Agent SDK and integration guide

A small standard-library Python client is available at `agentrellis.client.AgenTrellisClient`. Optional MCP tools are available with `pip install 'agentrellis-iq[mcp]'` and `agentrellis-mcp`. See [integration guidance](docs/integrations.md) for OTLP mapping, MCP setup and the separate outcome-verifier boundary.

## Architecture principles

1. **Portable identity:** task IDs and event schemas should work across runtimes.
2. **Evidence before confidence:** claims and completion need references to evidence.
3. **Least privilege:** each connector should receive only its granted scope.
4. **Append-only history:** corrections should be new events, not silent edits.
5. **No protocol reinvention:** adopt MCP, A2A and OpenTelemetry conventions.
6. **Self-host first:** customer event data should remain under customer control.

## Security notes

- Configure `AGENTRELLIS_API_KEYS` with high-entropy secrets; rotate them.
- Use TLS termination at a trusted reverse proxy.
- Use PostgreSQL for multi-worker deployments.
- Do not put prompts, secrets, access tokens or raw PII into event payloads.
- `AGENTRELLIS_ADMIN_KEYS` is a separate bootstrap-only credential map used solely to manage database-backed tenant API keys. Admin credentials cannot be used as normal API keys, verifier keys or vice versa.
- Database-backed API keys are stored only as SHA-256 token digests, shown once at creation, can be revoked, and can have an expiration timestamp. API and verifier roles remain distinct.
- `AGENTRELLIS_API_KEYS` grants normal tenant API access. `AGENTRELLIS_VERIFIER_KEYS` is a separate, least-privilege credential class: verifier keys can only append `outcome.verified` for their configured tenant; they cannot create tasks, list/read tenant tasks, or append ordinary agent events.
- The current bearer-token mapping is a bootstrap auth mechanism, not a complete enterprise IAM system. Workspace membership role records are administrative metadata; they do not authenticate human users or replace OIDC/SSO, which remains future work.
- Hash chaining detects accidental or unauthorized modification of stored events when the chain is checked. It does not prevent a privileged database operator from rewriting the entire chain. For stronger guarantees, periodically anchor signed chain heads in an external immutable store.
- Admin audit JSON/CSV export and stored-chain verification are implemented. Verification checks stored event hashes and links only; it does not fetch evidence URI bytes or independently authenticate evidence issuers.
- Do not expose the API publicly without rate limiting, request-size limits, key rotation and a security review.

## Roadmap

- [x] Tenant-scoped task ledger
- [x] Append-only events and hash-chain verification
- [x] Idempotent event ingestion
- [x] Docker and PostgreSQL configuration
- [x] Initial Alembic migration and migration-first startup
- [x] OpenTelemetry OTLP/HTTP JSON ingestion endpoint
- [x] Optional MCP server exposing task history and event append tools
- [x] Authenticated A2A task-update ingestion endpoint with retry-safe idempotency
- [ ] Full A2A JSON-RPC transport, agent-card discovery, streaming and artifact transfer
- [x] Evidence references with source URI, digest, media type and claim
- [ ] Evidence issuer identity and formal verification-method registry
- [ ] Signed event envelopes and key rotation
- [x] Database-backed API/verifier key creation, listing, expiration and revocation
- [x] Organization/workspace records and workspace-scoped API keys
- [ ] OAuth/OIDC and organization membership authentication
- [x] Admin audit metadata export (JSON/CSV) and stored-chain verification
- [x] Tenant-scoped agent dashboard and summary API
- [ ] Distributed rate limiting, tenant quotas and abuse controls
- [ ] Native OpenAI Agents SDK, LangGraph, CrewAI, AutoGen and local-runtime adapter recipes
- [ ] Shared project room, agent registry, decision memory and knowledge freshness controls
- [ ] Load, chaos and security tests

## Development

```bash
pip install -e '.[dev]'
pytest
ruff check .
```

## Project status and production boundary

This is an early developer preview, not a production-certified governance or compliance product. The current release has a tested API MVP, but it does not yet include native integrations for specific agent platforms, OIDC/enterprise IAM, signed event envelopes, external immutable anchoring, mature key rotation, rate limiting, or production-grade operational runbooks. PostgreSQL and Docker deployment still require live environment validation before production use. See the release-readiness checklist in docs/release-readiness.md for repository, distribution and production gates.

## License

Apache-2.0. See [LICENSE](LICENSE).
