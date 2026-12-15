# AgenTrellis IQ — Product vision and multi-agent workspace

## The simple idea

AgenTrellis should help people bring the AI agents they already use into one shared workspace. A team might ask ChatGPT to plan, Claude to review, Gemini to research, and a local agent to run tools. The models and orchestration stay where they are. AgenTrellis gives the work a shared identity, a trustworthy history, and a safe way to hand context from one agent to another.

The product is not meant to become another chatbot or a replacement for every agent framework. It is the shared context, evidence and accountability layer around them.

## The experience we want to build

A future AgenTrellis workspace should make six things obvious:

1. **What are we trying to achieve?** A project room groups a goal, tasks, decisions, owners and deliverables.
2. **Which agents are involved?** An agent roster records each participant's declared capabilities, runtime, owner, allowed scopes and connection status. Declared skills are not proof of competence; the product should show test evidence separately.
3. **What has happened so far?** A chronological activity stream shows task starts, handoffs, tool outcomes, approvals, artifacts, failures and verification.
4. **What context can the next agent safely use?** A versioned context capsule carries authorized facts, evidence references, freshness and integrity status. Payloads remain excluded by default.
5. **What does the business mean?** A tenant-controlled knowledge map can link customers, projects, contracts, products, incidents, documents and decisions. Every relationship needs provenance and a source.
6. **Can we trust the result?** The interface separates an agent's claim, a tool observation and an independently verified postcondition.

## Product layers

| Layer | Product capability | Design rule |
|---|---|---|
| Work context | Projects, shared task IDs, decisions, handoffs and timelines | Keep useful work records; do not collect private chain-of-thought or every token. |
| Knowledge context | Connectors to approved documents and systems | Check source permissions at retrieval time; preserve owner, source, timestamp, freshness and revocation. |
| Business meaning | Tenant-defined entity types, metrics and relationships | Make schemas explicit, versioned and customer-controlled. |
| Agent ecosystem | Agent Skill, MCP, SDK, A2A and framework recipes | One stable event/task model across adapters; no vendor lock-in. |
| Trust and operations | Event integrity, scoped identities, approvals, verification and audit export | Hash integrity is not identity, authorization or factual truth. |

## Multi-agent collaboration model

AgenTrellis should record collaboration without becoming the hidden orchestrator:

1. A human or an existing orchestrator creates a project and shared task.
2. The coordinator selects agents using declared capabilities and its own policy. AgenTrellis records the selection and the reason when provided.
3. Each agent uses its own scoped credential and the same task identity. It records meaningful events, tool results and artifact references.
4. Before a handoff, the sender records the receiving agent and the task state. The receiver fetches a fresh context capsule and checks its integrity and authorization.
5. Sensitive or irreversible actions require an explicit approval event from an authorized human or policy service.
6. A separate verifier checks the requested postcondition and records `outcome.verified` with evidence. Otherwise the result remains reported or unverified.
7. The workspace shows blockers, disagreement, rework, evidence gaps and provider-reported latency/cost where those measurements are available.

## Developer adoption: make it a small addition to an existing agent

The first-run experience should be intentionally lightweight:

- Install the `agentrellis` Agent Skill in the platform's supported skill directory.
- Connect the `agentrellis-mcp` server when the agent client supports MCP.
- Otherwise use the standard HTTP API or Python SDK.
- Create one task, give its ID to a second independent agent, and retrieve a context capsule before continuing.

The portable skill is instructions, not a credential or an integration by itself. MCP provides authenticated tools. A platform is only listed as supported after a clean install and end-to-end interoperability test on that platform.

## New ideas to validate

- **Agent team templates:** reusable Research → Plan → Build → Review → Verify recipes that existing orchestrators can run.
- **Cross-model review room:** compare independent findings, surface disagreements and require evidence before a conclusion is verified.
- **Decision memory:** retain decision summaries, owners, rationale references, expiry/revisit dates and superseding decisions.
- **Knowledge freshness monitor:** flag stale, revoked or superseded references before an agent reuses them.
- **Reliability scorecards:** show verified outcome rate, handoff failures, tool errors, rework and latency with transparent definitions and sample sizes. Avoid one opaque quality score.
- **Portable audit export:** export event history, evidence manifest, approvals and verifier attestations in an open format.
- **Community connector catalogue:** allow third parties to contribute versioned adapters with declared permissions, data handling, provenance and test results.

## Build sequence

### Phase 1 — Publishable developer kit

Publish the complete source, keep CI green, package the Agent Skill and MCP connector, and provide two working independent-agent examples. Acceptance: a new developer can connect two different agents to one local task and inspect a handoff without editing core source.

### Phase 2 — Shared project room

Add project grouping, agent roster, timeline, artifact references, approvals and a context-capsule preview. Acceptance: a user can answer who did what, what evidence exists, what is blocked and what remains unverified.

### Phase 3 — Permission-aware knowledge

Add a connector contract, source ACL checks, provenance, freshness, revocation and a small tenant ontology. Acceptance: an unauthorized or revoked source is never returned in a context capsule.

### Phase 4 — Protocol completeness

Expand A2A JSON-RPC, task streaming/push and artifact references against the current protocol conformance fixtures. Acceptance: independent implementations pass interoperability tests; do not infer conformance from accepting a task-shaped JSON payload.

### Phase 5 — Hosted public beta

Add managed PostgreSQL, TLS, OIDC, scoped keys, quotas, backups, monitoring, abuse controls and a security review. Acceptance: tenant isolation, key rotation, restore and incident runbooks are exercised before inviting external users.

## Competitive positioning

Microsoft IQ is a useful reference for the value of a shared context layer spanning work, knowledge, business semantics and the web. AgenTrellis should not claim feature parity with Microsoft's connectors, governance, data estate or enterprise platform. Its independent wedge is openness across model vendors and runtimes, developer-first installation, self-hosted control, portable handoffs, evidence lineage and independent outcome verification.

## Non-goals

- Running foundation models or replacing the user's orchestrator.
- Automatically learning from private conversations or storing chain-of-thought.
- Bypassing source-system permissions.
- Treating agent self-reports or a valid hash chain as proof of truth.
- Claiming enterprise ontology, connector breadth or compliance certification before those capabilities are implemented and independently tested.

## Research references

- [Microsoft IQ documentation](https://learn.microsoft.com/en-us/microsoft-iq/)
- [Microsoft IQ product overview](https://www.microsoft.com/en-us/ai/microsoft-iq)
- [Agent Skills specification](https://github.com/agentskills/agentskills)
- [A2A protocol specification](https://a2a-protocol.org/dev/specification/)
- [OpenTelemetry GenAI semantic conventions](https://github.com/open-telemetry/semantic-conventions-genai)
