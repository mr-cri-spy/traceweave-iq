# Product specification — AgenTrellis IQ

## Product thesis

AgenTrellis is a vendor-neutral, self-hostable operational record for work performed across independent AI agents. It correlates tasks, handoffs, tool activity, artifacts, approvals and verified outcomes without replacing agent runtimes or provider control planes.

## Initial user

An engineering/platform team that operates at least two agent frameworks or providers and needs to reconstruct multi-agent task execution across them.

## First workflow

1. Create one stable task ID.
2. Correlate agent and tool activity to that task.
3. Record handoffs and artifact references.
4. Record an agent-reported result.
5. Have a separate verifier check the real-world postcondition.
6. Produce an ordered, integrity-checkable task timeline.

## Differentiation hypothesis

The wedge is not agent discovery, generic orchestration, memory or telemetry collection alone. It is the combination of a portable task identity, cross-runtime event history, first-class evidence references, a separate outcome-verifier trust boundary and self-hosted storage. This hypothesis must be validated against existing products and customer workflows.

## Non-goals for v0.1

- Running or hosting foundation models.
- Replacing LangGraph, OpenClaw, Hermes, A2A or MCP.
- Replacing Palantir, Microsoft IQ, Google Gemini Enterprise or enterprise IAM.
- Claiming business outcomes from agent self-reports.
- Storing raw prompts, secrets or full customer documents by default.

## Acceptance criteria for the first pilot

- Two distinct agent runtimes can emit events under one task ID.
- Retries do not duplicate events when the same idempotency key is reused.
- Reusing an idempotency key with different content is rejected.
- Ordinary agent credentials cannot verify outcomes.
- Verified outcomes require at least one evidence reference.
- Tenant A cannot read Tenant B's tasks or events.
- Mutating a stored event causes integrity verification to fail.

## Product direction: portable agent context and evidence mesh

The longer-term ambition is an open, provider-neutral intelligence layer that can sit beside many chatbots and agent runtimes. It should borrow the useful product lesson from enterprise IQ systems—shared context, reusable knowledge, business meaning and governance—without claiming parity with their proprietary data estates or connectors.

AgenTrellis should grow through five interoperable layers:

1. **Work context:** stable task/context identifiers, handoffs, decisions and timelines.
2. **Knowledge references:** pointers to approved documents and systems, with source, owner, freshness and access policy; store references and metadata by default, not copied secrets.
3. **Business meaning:** optional tenant-defined entity types and relationships, so agents can resolve terms such as customer, contract, product and incident consistently.
4. **Agent skills and tools:** a portable Agent Skill plus MCP tools/resources, SDKs and framework adapters that let existing agents participate.
5. **Trust and evidence:** append-only history, provenance, scoped access and a verifier boundary that distinguishes reported claims from checked outcomes.

The near-term differentiator should be the **portable context capsule**: a permission-scoped, versioned handoff package that a receiving agent can consume without needing the same model vendor or runtime. The first MCP implementation exposes `get_task_context`; payload inclusion is opt-in and reported completion remains distinct from independent verification.

This is a product hypothesis, not a claim that AgenTrellis already provides enterprise-wide semantic search, a knowledge graph, data connectors, policy enforcement or automatic learning. Those capabilities need explicit connectors, ontology governance, evaluation and customer validation.
