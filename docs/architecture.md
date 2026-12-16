# Architecture and trust boundaries

## Current MVP

The API accepts events from authenticated tenant clients and persists an ordered event stream for each task. Every event is linked to the previous event by a SHA-256 digest over canonical JSON. Event payloads are treated as untrusted data.

## Trust boundaries

- Client -> API: bearer token authenticates a tenant.
- API -> database: tenant ID is derived from the token map, never trusted from request body.
- Agent -> adapter: agent output is untrusted; it cannot self-assert independently verified completion.
- Verifier -> ledger: only a trusted verifier integration should emit `outcome.verified`.

## Event integrity

Each task starts from a fixed genesis hash. For event N:

`event_hash[N] = SHA256(canonical_event[N] + previous_hash[N])`

The canonical event includes the event ID, tenant ID, task ID, sequence, type, actor, timestamp, payload and previous hash. This provides tamper evidence for the stored sequence, not non-repudiation. A database administrator could rewrite the entire chain. Future signed envelopes and external anchoring are required for stronger assurances.

## State transitions

- pending -> running
- running -> waiting_approval
- waiting_approval -> running
- running -> completed (only through outcome.verified)
- any non-terminal -> failed or cancelled
- terminal tasks reject further events

## Production hardening still required

1. Alembic migrations and controlled schema rollout.
2. OAuth/OIDC, tenant membership and per-agent scopes.
3. Rate limiting, request body limits and abuse controls.
4. Event payload schema registry and retention policies.
5. External immutable anchoring / signing.
6. Outbox pattern for reliable downstream event delivery.
7. Concurrency testing for sequence allocation.
8. Backup/restore drills, metrics, tracing and alerting.
9. Threat model and independent security review.
10. Integration tests against PostgreSQL.


## Credential scopes

Normal tenant API credentials can create and read tenant tasks and append ordinary events. Verifier credentials are a separate least-privilege class: they can only append `outcome.verified` events for the tenant to which they are mapped. They cannot create tasks, read task data, or append other event types. This separation reduces the chance that an agent can self-certify its own completion.

## Portable context capsule

The MCP adapter exposes `get_task_context(task_id, include_payloads=false)`. It composes the tenant-authorized task, ordered events and hash-chain integrity result into a versioned capsule. The default response excludes event payloads to reduce accidental disclosure. Callers may opt in to payloads only when the receiving agent is authorized to see them.

The capsule explicitly labels event content as untrusted and distinguishes `outcome.reported` from `outcome.verified`. A valid hash chain means the stored sequence is internally consistent; it does not prove that a claim is true, that an actor is who it says it is, or that an external artifact remains available.

The capsule is a handoff primitive, not a shared-memory free-for-all. Future context retrieval must enforce source-level ACLs, tenant boundaries, retention, freshness and purpose limitation before content is exposed to an agent.


## Organization and workspace scope

A bootstrap administrator token is mapped to one organization tenant identifier. Creating that organization creates a default workspace whose tenant identifier is the existing legacy tenant ID, preserving existing task and event isolation. Additional workspaces receive independent tenant identifiers; API keys can be issued directly for one workspace. Tasks and events continue to be filtered by the tenant identifier derived from the authenticated credential.

Workspace membership records store an external principal label and an assigned role. They are directory/governance metadata only in this release: without OIDC or another trusted human identity provider, they are not used to authenticate a person or to grant interactive UI access. Administrative operations remain protected by the out-of-band organization bootstrap credential.
