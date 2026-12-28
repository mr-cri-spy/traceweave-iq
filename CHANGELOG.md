# Changelog

## 0.1.0 — developer preview
## 0.3.0 — developer preview

- Added request budgets, credential rotation and pinned OIDC viewer authentication.
- Added durable read-only integrity recovery jobs and structured choice conflicts.
- Added a network-disabled public sample builder and release-candidate workflow.


- Tenant-scoped task API and ordered event history.
- Versioned event envelope and first-class evidence references.
- SHA-256 per-task hash chain and integrity endpoint.
- Idempotent event ingestion with request fingerprint checks.
- Separate verifier credentials; verified outcomes require evidence.
- PostgreSQL deployment template, Alembic migration and Docker Compose.
- Standard-library Python client and integration guidance.

## 0.2.0 — developer preview

- Added viewer-only keys and typed plan proposals with digest-bound administrator approval.
- Fixed recovery invocation event identity and container migration packaging.

- Added authenticated OTLP/HTTP JSON trace ingestion with tenant/task checks and atomic batch commits.
- Added authenticated A2A task-update ingestion for correlated Task and TaskStatusUpdateEvent-like payloads.
- Added retry-safe idempotency for repeated A2A task/context/state updates.
- Kept remote A2A completion at `outcome.reported`; verification remains restricted to the independent verifier credential.
- Added optional MCP stdio tools with ordinary agent credentials and no verifier capability.
- Enforced request-size limits for both Content-Length and streamed request bodies.
- Added deployment guidance for a future PyPI Trusted Publishing and GHCR release process; no package/container publishing workflow is currently present.
- Expanded CI to compile, test, lint and build the Python wheel; expanded tests for ingestion, batch rollback, A2A mapping and timestamp validation.

- Added a portable Agent Skill for connecting MCP-compatible agents to AgenTrellis.
- Added a versioned context-capsule helper and MCP `get_task_context` tool; payloads are excluded by default and reported outcomes remain distinct from independently verified outcomes.
- Added an agent integration guide and MCP host configuration example.

### Added
- Multi-agent product vision covering shared project rooms, agent rosters, permission-aware context, tenant-controlled knowledge relationships, approval gates and transparent reliability metrics.
- Runnable SDK example showing two independent agents recording a shared task and handoff.
- Added tenant-scoped administrative audit export (JSON/CSV) and stored event-chain verification.
- Added a tenant-scoped operational dashboard with bounded recent activity and task summaries.

### Fixed
- Dashboard outcome totals now aggregate the full tenant event history rather than only the visible recent-activity page.

## Repository hardening — unreleased

- Replaced the write-enabled source-bundle publishing workflow with a read-only validation workflow; it no longer commits or pushes to main.
- Disabled persisted checkout credentials in the primary CI jobs.
- Added a release-readiness checklist and corrected distribution documentation to state that PyPI/GHCR publishing workflows are not yet configured.

## Security hardening — unreleased

- Neutralized spreadsheet formula prefixes in CSV audit-export cells while preserving original values in JSON exports and stored records.
- Added regression coverage for formula-like task titles and actor identifiers in audit CSV exports.
