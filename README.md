# TraceWeave IQ

Evidence-first operational ledger for AI-agent work across independent runtimes.

**Status:** early MVP / developer preview. Not production-certified. See the complete source archive committed as `traceweave-iq-source.zip` in this repository.

## What it is

A self-hostable, tenant-scoped record of task identity, agent handoffs, tool outcomes, artifacts, approvals, evidence references and independently verified completion. It complements agent runtimes and protocols rather than replacing them.

## Current MVP

- Tenant-scoped bearer-token authentication
- Append-only, ordered task event history
- SHA-256 per-task hash chain and integrity verification
- Versioned event envelope and typed evidence references
- Separate verifier credentials for verified outcomes
- Idempotent event ingestion
- SQLite development and PostgreSQL deployment configuration
- FastAPI service, Python SDK, Docker Compose, Alembic scaffold and tests

## Source

Download `traceweave-iq-source.zip` from this repository and follow the included README for setup and development.

## Important limitations

This is not yet production-certified. PostgreSQL live validation, OIDC, key rotation, rate limiting, external immutable anchoring, load/chaos testing, security review and native runtime integrations remain outstanding. Do not use it as the sole audit control for sensitive production workloads.

## License

Apache-2.0. See `LICENSE` in the source archive.
