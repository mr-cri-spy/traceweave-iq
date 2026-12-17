# Enterprise Intelligence OS — Product and Architecture Direction

Status: proposed architecture baseline (2026-12-18)
Working product name: JEV Genesis Enterprise Intelligence OS
Core repository: AgenTrellis IQ (this repository)
Related domain demonstrator: DragData (IRS/tax ontology and evidence lineage)

## 1. Product thesis

Build an open, self-hostable enterprise intelligence and execution platform. A business user states an outcome in natural language. The platform turns that goal into a governed, inspectable plan; discovers and connects authorized data; builds or extends a domain ontology; coordinates bounded agents and deterministic services; proposes actions; obtains approvals; executes authorized actions; and verifies outcomes with evidence.

Promise: one goal can initiate an end-to-end workflow. It is not a promise that one prompt can safely bypass data access, domain validation, credentials, approvals, or production change control.

Do not claim superiority to Palantir without comparative benchmarks and customer evidence. Compete through openness, portability, goal-to-execution automation, transparent economics, extensible connectors, and verifiable outcomes.

## 2. Existing assets to preserve

### AgenTrellis IQ (this repository)
Preserve its existing cross-runtime task ledger, tenant-scoped event history, hash-chain integrity checks, evidence references, separate verifier authority, workspace scoping, and agent handoff model. Extend it into the execution and audit control plane; do not discard the MVP or misrepresent its current preview status as production-certified.

### DragData (separate repository)
Preserve as the first domain-specific vertical and validation case: IRS source authority, tax-year-aware ontology, bitemporal facts and rules, hybrid retrieval, deterministic calculations, evidence lineage, and synthetic W-2-to-Form-1040 walkthrough. It is not a complete or filing-ready tax engine. Do not move private taxpayer records into the public platform.

## 3. Customer problem statement to validate

The initial customer context is Nagesh Pabbisetty's IRS.gov ontology and agent workflow. The concrete requirements discussed are:
- Explain the ontology, syntax, semantics, and how authoritative IRS material becomes governed machine-readable concepts.
- Connect source/account inputs to destination/account tax forms with field-level dependencies and traceability.
- Handle tax-year and source-version changes without silently applying current rules to prior years.
- Combine hybrid retrieval with structured graph reasoning.
- Keep authoritative calculations deterministic and reproducible; LLMs may extract, classify, explain, and propose, but must not invent tax rules or perform authoritative arithmetic.
- Show source citations, provenance, lineage, confidence/review status, and missing/conflicting evidence.
- Compare the architecture honestly with Microsoft Fabric IQ and Palantir Foundry.
- Support cross-model review and a reproducible live demonstration.

These are the known project requirements, not proof that all IRS or Nagesh acceptance criteria have been met. Obtain a written acceptance checklist and validate every workflow with the client.

## 4. Competitive differentiation hypotheses

Palantir Foundry already integrates data, ontology objects/links, logic, actions, workflows, model operations, and granular governance. The product must compete at this system level, not as a dashboard or thin graph wrapper.

Differentiation hypotheses to test with customers:
1. Goal compiler: natural-language objective -> typed requirements, constraints, success metrics, plan, dependencies, and approval gates.
2. Open ontology: export/import with documented schemas and portable formats; no proprietary-only source of truth.
3. Agent-neutral execution: adapters for MCP, A2A, OpenTelemetry, LangGraph and other runtimes, with a durable cross-runtime task ledger.
4. Evidence-first reasoning: every material claim and completed task links to source evidence, rule/model version, and verifier result.
5. Human-governed actions: policy simulation, least-privilege credentials, approval thresholds, idempotency, rollback/compensation, and immutable audit events.
6. Transparent deployment: self-hostable Docker/Kubernetes and cloud deployment profiles with customer-owned data and keys.
7. Fast vertical onboarding: reusable domain packs that generate ontology, connectors, validation rules, dashboards, and workflow templates from reviewed specifications.

Do not market implementation cost, speed, or quality advantages until measured in pilots.

## 5. Target architecture

### Experience layer
- Goal workspace and guided goal intake.
- Generated execution plan with assumptions, acceptance tests, dependencies, risks, cost estimate, and approval gates.
- Ontology/knowledge graph explorer with provenance and time travel.
- Agent activity and task ledger.
- Decision workbench, simulation comparisons, approvals, and outcome scorecards.
- Admin center for tenants, users, policies, connectors, models, budgets, and audit.

### Control plane
- Goal compiler and typed plan schema.
- Policy engine and approval service.
- Agent registry, capability manifests, and least-privilege tool grants.
- Model gateway abstraction and per-tenant model policies.
- Workflow state machine, durable queues, retries, idempotency, cancellation, and compensation.
- Evaluation harness and independent outcome verifier.
- AgenTrellis event ledger as the durable cross-runtime execution record.

### Data and intelligence plane
- Connector SDK with read-only default scopes and explicit write grants.
- Ingestion, schema discovery, quality checks, normalization, and data contracts.
- Open ontology language for entity, relationship, property, action, rule, temporal validity, and provenance.
- PostgreSQL as transactional system of record; pgvector for retrieval; graph backend behind a replaceable interface.
- Object storage for customer-controlled documents and artifacts.
- Hybrid retrieval: lexical + vector + graph traversal + authoritative source ranking.
- Deterministic rules and calculation services separated from probabilistic model outputs.
- Lineage from source -> normalized fact -> ontology object -> rule/model -> decision -> action -> verified outcome.

### Execution and runtime
- LangGraph for bounded agent workflows; do not let agents directly execute arbitrary shell or unrestricted network calls.
- MCP/A2A adapters and OpenTelemetry event ingestion.
- Sandboxed task workers, resource quotas, timeouts, egress policy, and secret isolation.
- Approval-gated write actions, dry-run mode, replay, and compensation handlers.

## 6. Model decision

Use OpenRouter as the model gateway. Initial primary reasoning/coding model: `anthropic/claude-sonnet-5.5`, subject to live catalog, tool-calling, privacy, region, and cost checks at deployment time. Use a separately configured reviewer model from another provider for high-impact plans and code review. Use a smaller open-weight model for low-risk classification and extraction only after evaluation.

Never hard-code one model as a trusted authority. Route by task class, benchmark quality, cost, latency, context, data residency, and tenant policy. Store model IDs and prompt versions with each run. Keep a deterministic non-LLM path for calculations and policy decisions.

## 7. Initial technology choices

- Backend/API: Python, FastAPI, Pydantic.
- Frontend: Next.js, TypeScript.
- Orchestration: LangGraph with durable workflow state.
- Database: PostgreSQL; Supabase may provide managed Postgres/auth/storage for the first hosted pilot, behind portable interfaces.
- Vector retrieval: pgvector.
- Graph: start with PostgreSQL-backed graph tables and a graph repository interface; evaluate Neo4j only when measured graph workloads justify the operational cost.
- Object storage: S3-compatible interface; AWS S3 for an AWS deployment.
- Events/queues: start with PostgreSQL outbox + managed queue; introduce Redpanda/Kafka only when throughput/streaming requirements justify it.
- Identity: OIDC-compatible identity provider; enforce tenant and workspace isolation server-side.
- Observability: OpenTelemetry, structured logs, metrics, traces, and Langfuse-compatible model telemetry with PII controls.
- Delivery: GitHub Actions, container builds, migration gates, SBOM, image scanning, staged deployments, rollback.
- Deployment: containerized AWS profile for production; Render or Supabase-hosted services may be used for a low-cost non-sensitive preview after workspace and security review.

Avoid premature microservices. Begin as a modular monolith with separately scalable workers and clear domain boundaries.

## 8. Security and production gates

No production launch until all applicable gates pass:
- OIDC/SSO, MFA policy, RBAC/ABAC, tenant isolation tests, and audited admin operations.
- Secrets in a managed secret store; never in source, prompts, logs, or chat.
- Encryption in transit and at rest, key rotation, backup/restore drills, retention/deletion controls.
- Connector allowlists, scoped credentials, outbound network policy, SSRF defenses, file scanning, and prompt-injection defenses for retrieved content.
- Sandboxed execution, quotas, rate limits, idempotency, replay protection, and kill switches.
- Human approval for financial, legal, tax, medical, employment, security, or other consequential actions.
- Independent verification for outcome claims; reported completion is not verified completion.
- Threat model, dependency/license review, SBOM, SAST/DAST, container scanning, penetration test, incident runbooks, and disaster recovery.
- Load, failure, migration, concurrency, and tenant-isolation tests.
- Customer data processing agreement, residency controls, and explicit opt-in before sending sensitive content to any external model provider.

## 9. Delivery phases and acceptance criteria

### Phase 0 — Evidence and scope
- Capture written client pain points, user roles, data sources, workflow, success metrics, security requirements, and acceptance criteria.
- Map the IRS demonstration scope precisely; list exclusions and unresolved tax rules.
- Produce a competitor matrix based on verified capabilities, not marketing claims.

### Phase 1 — Goal compiler vertical slice
- User submits one goal.
- System returns a typed plan, assumptions, risks, connector needs, success metrics, and approval gates.
- User edits/approves the plan.
- Plan persists as AgenTrellis task and append-only events.
- Every plan has schema validation, deterministic tests, and a replayable trace.

### Phase 2 — Governed data and ontology
- Add one read-only connector and a synthetic dataset.
- Discover schema and propose ontology changes.
- Require human review before publishing ontology changes.
- Store provenance, temporal validity, schema version, and lineage.
- Demonstrate hybrid retrieval with citations and explicit unknown/conflict states.

### Phase 3 — Agent execution and verification
- Add bounded specialist agents with explicit tool grants.
- Dry-run all actions first.
- Add approvals, idempotency, retry/cancel, compensation, and independent verification.
- Show reported vs verified outcomes in dashboard.

### Phase 4 — IRS/Nagesh pilot
- Rehearse the exact agreed IRS workflow using synthetic or properly authorized data.
- Verify every field mapping and tax rule against authoritative IRS sources.
- Obtain qualified tax-domain review; do not file returns or claim complete coverage.
- Run independent Claude/Copilot/Gemini review and resolve disagreements with source evidence.
- Demonstrate source -> ontology -> calculation -> Form 1040 field -> reviewer evidence.

### Phase 5 — Production deployment
- Complete security, privacy, reliability, legal/licensing, cost, and customer acceptance gates.
- Deploy dev/staging/prod separately with rollback and backups.
- Run smoke tests and monitor SLOs, errors, spend, model drift, and connector health.
- Launch only the workflows that passed acceptance.

## 10. Non-negotiable product rules

- One prompt starts a governed process; it does not bypass credentials, missing information, customer authorization, approvals, or tests.
- Never claim a deployment, integration, or outcome is complete until independently checked.
- Never use production/customer data in demos or model calls without authorization and controls.
- Never treat an LLM answer as an authoritative rule, calculation, or verified outcome.
- Prefer open standards and portable formats; document every proprietary dependency.
- Show uncertainty, missing data, conflicts, costs, and blocked actions visibly.
- Keep customer data and encryption keys under customer control wherever possible.

## 11. First release definition

The first credible release is not "Palantir replacement for every enterprise." It is a self-hostable, tenant-safe goal-to-verified-workflow platform with:
- goal compiler;
- connector and ontology proposal flow;
- evidence-grounded hybrid retrieval;
- bounded multi-agent execution;
- deterministic rule/action services;
- approval and audit trail;
- independent outcome verification;
- one working IRS ontology demonstration;
- reproducible deployment and security evidence.

Success is measured by a real customer completing one agreed workflow faster, with better traceability and no loss of control—not by feature count.
