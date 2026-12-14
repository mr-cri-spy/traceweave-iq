# AgenTrellis IQ

**A vendor-neutral operational record for AI-agent work across independent runtimes.**

AgenTrellis connects task identity, agent handoffs, tool activity, artifacts, approvals and outcome evidence in one portable, self-hostable event history.

> **Status:** early MVP / developer preview. Not production-certified. Native runtime connectors and several enterprise security controls remain on the roadmap.

## Why it exists

Agent teams increasingly span multiple runtimes, models, tools and vendors. Their execution records are fragmented across provider dashboards, logs and workflow systems. AgenTrellis explores a neutral layer for correlating that work without replacing the systems that execute it.

AgenTrellis is not an agent runtime, orchestrator, model gateway or generic prompt-observability dashboard. It complements MCP, A2A and OpenTelemetry by receiving normalized lifecycle events. Its differentiation hypothesis is a durable cross-runtime task record with explicit evidence and a separate verification authority. That hypothesis still needs customer validation.

## MVP capabilities

- Tenant-scoped bearer-token authentication
- Append-only, ordered task event history
- Per-task SHA-256 hash chain and integrity verification
- Versioned event envelopes and typed evidence references
- Separate verifier credentials for independently verified outcomes
- Idempotent event ingestion
- SQLite development and PostgreSQL deployment configuration
- FastAPI service, Python SDK, Docker Compose, Alembic scaffold and automated tests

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

## Event vocabulary

`task.created`, `agent.started`, `agent.handoff`, `tool.started`, `tool.succeeded`, `tool.failed`, `artifact.created`, `approval.requested`, `approval.granted`, `outcome.reported`, `outcome.verified`, `task.failed`, `task.cancelled`.

An agent reporting success is not equivalent to a verified outcome. Only a separately configured verifier credential can append `outcome.verified`; verifier credentials cannot create tasks, read tenant data or append ordinary agent events.

## Roadmap

- [x] Tenant-scoped task ledger
- [x] Append-only events and hash-chain verification
- [x] Idempotent event ingestion
- [x] Typed evidence references and verifier credential separation
- [ ] OpenTelemetry OTLP ingestion adapter
- [ ] MCP server for task history and event ingestion
- [ ] A2A task adapter
- [ ] OpenClaw and Hermes example adapters
- [ ] OIDC/enterprise identity, key rotation and rate limiting
- [ ] Signed event envelopes and external immutable anchoring
- [ ] PostgreSQL live validation, load/chaos testing and independent security review

## Production boundary

This is an early developer preview, not a production-certified governance or compliance product. PostgreSQL and Docker deployment still require live environment validation. Do not use it as the sole audit control for sensitive production workloads.

## License

Apache-2.0. See [LICENSE](LICENSE).
