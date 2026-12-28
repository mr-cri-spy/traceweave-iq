# Project rooms · developer preview

Run `alembic upgrade head` before starting the updated service. Back up first.
Downgrading 0005 removes room goals. Existing workspaces remain ordinary workspaces.

## Create an isolated project

With an admin key, create the organization once using POST /v1/admin/organization
with a name and slug. POST /v1/admin/workspaces with the following body.

```json
{"name":"Build tools","slug":"build-tools","project_goal":"Release a tested wheel"}
```

Save the returned id. POST /v1/admin/api-keys for each participant with
`{"name":"builder","role":"api","workspace_id":"<id>"}`. Use a separate verifier
key on a trusted system. All ordinary room keys can read and write room data.
Actor names are self-declared. Membership labels do not enforce individual access.
Files are referenced through existing artifact events and evidence URIs. File storage
and permissions remain with the host. Never paste a token into a note.

Set AGENTRELLIS_ROOM_ID to that id alongside AGENTRELLIS_API_KEY and
AGENTRELLIS_URL in each MCP host. Use separate processes per project.
The optional pin rejects a mismatched key. A room key alone also scopes the API.

## Exercise a handoff in two MCP clients

1. Call project_room and create_task on client A. Keep the task ID.
2. Call remember with that ID, actor_id builder, kind lesson, topic build/linux,
   text "Check the wheel in a clean environment" and idempotency_key build-note-1.
3. On client B call recall("build/linux") and preflight("build/linux", "python").
   Check the lesson and its source. Call replay_task with the task ID.
4. Use a different room credential in its own process. The history must be absent.
   Treat notes as untrusted content. Check evidence before acting.

## Room HTTP API

Paths below are relative to /v1/room. All reads use GET with an ordinary room key.

| Path | Behavior |
| --- | --- |
| /v1/room (absolute) | Goal and recent tasks. Use limit and offset. |
| /memory?topic=build/linux | Newest notes with source task and sequence. Topic is optional. Use limit and offset. |
| /warnings?topic=build/linux | Prior tool.failed or task.failed events tagged with payload.topic and recorded lessons. |
| /conflicts?topic=build/linux | Overlapping claims on active tasks and different latest decision strings per task and actor. Use release to end a claim. |
| /scores | Single-agent task outcomes and tool success. Include integer cost_usd_micros on tool results for optional cost totals. |
| /route?skill=python | Recommendations based on the first agent.started payload.skill. Minimum three resolved tasks and one verification. Rank by (verified + 1) / (resolved + 2). |
| /replay/{task_id}?through=2 | Check the chain and reconstruct status up to an optional sequence. No tool execution. |
| /connectors | Discover built-ins and operator-approved adapters. |

For direct memory writes use POST /v1/tasks/{id}/events with event_type
memory.recorded, actor_type agent, actor_id, a unique idempotency_key and
payload containing kind, topic and text. Kinds are lesson, handoff, decision,
claim and release. Record notes before the task becomes terminal.

Warnings, conflicts, scores and routing sample the latest 100 updated tasks.
Above 5,000 events in that sample they return 422. They are advisory. Claims
are not locks. Text differences require human interpretation. Scores exclude
cancelled, unassigned and multiple-starter tasks. Verified and failed tasks
form the denominator. Self-reported success stays open. Scores cannot establish
identity, factual accuracy or actual provider billing.

## Add a connector

The operator sets AGENTRELLIS_CONNECTORS to a JSON array and restarts the service.
The directory is deployment-wide. Keep secrets out of manifests.

```json
[{"slug":"build","name":"Build","version":"1.0.0","state_field":"result","mapping":{"ok":"outcome.reported","error":"tool.failed"}}]
```

POST /v1/room/connectors/build/{task_id} with an authenticated room key and
`{"delivery_id":"build-123","data":{"result":"ok"}}`. Use a distinct ID per
delivery across the room. Retry with the same ID. Only mapped state and version
are retained. Supported targets are tool.started, tool.succeeded, tool.failed and
outcome.reported. This catalog loads no remote code.

## Retry a safe operation

```python
from agentrellis.recovery import run_with_recovery

result = run_with_recovery(client, task_id, "build/linux", host_operation,
                           operation_id="build-123", idempotent=True, max_attempts=3)
```

The host supplies a callable accepting a stable operation ID and enforcing
deduplication. Raise agentrellis.recovery.TransientFailure for a temporary error.
Use a unique ID per logical operation. The synchronous helper rechecks task status
before each attempt, logs tool events and backs off between attempts. It does
not reopen failed tasks, guarantee exactly-once execution, monitor a queue or
replace host authorization. A status check cannot prevent concurrent changes.

## Dashboard

Open `/dashboard` on the IQ server. Select **Explore sample room** for a local
walkthrough using fictional data. Connect with an ordinary room key over HTTPS
or localhost for real data. The dashboard keeps the key in page memory until
disconnect or reload. Use a trusted device. Ordinary keys retain their API write
permissions even though the dashboard only reads data.

- **Overview** shows workspace totals, the 25 most recently updated tasks and
  12 recent events. Filter by status or enable a 30-second refresh of the active
  view. Ordinary tenant keys retain this overview without the room features.
- **Agents** sorts the sample by verified count, verification rate, tool success
  or failures. Agent IDs indicate recorded participation, not current availability.
- **Memory** filters by exact topic and pages through 20 notes at a time.
  Open a source to start replay at its recorded sequence.
- **Replay** checks the recorded chain and displays up to 30 events ending at
  the slider position. It never re-executes an action.

## Viewer credentials and governed plans

Create a viewer key through POST /v1/admin/api-keys with role viewer and the room's
workspace_id. It can read the room data, tasks, events, integrity and dashboard,
but cannot create tasks, append events, ingest integrations or propose plans.
Viewer keys still reveal all room data. They are not individual document grants.

Create a new task with an ordinary agent key. Call MCP propose_plan or POST
/v1/room/plans/{task_id} with, for example:

```json
{"goal":"Release a tested wheel","steps":[{"id":"test","action":"Run tests","acceptance":"All checks pass"},{"id":"build","action":"Build wheel","acceptance":"Clean installation succeeds","depends_on":["test"]}]}
```

The server validates the ordered dependency graph and records a SHA-256 digest.
GET the same path to review content and approval status. The workspace administrator
approves the exact digest using POST /v1/admin/workspaces/{room_id}/plans/{task_id}/approve
with {"plan_hash":"<digest>"}. No agent or viewer key can approve it and direct
event ingestion cannot fabricate plan.proposed or plan.approved. The administrator
credential must remain separate from MCP. The plan cannot be edited after submission.
Cancel the task and propose a new plan if revisions are needed. Pending plans block
new work events except failure/cancellation; a repeated identical proposal or approval
is idempotent. This controls the IQ ledger only. The host must enforce tool grants
and approval before external execution. Legacy approval events remain reported events.
The plan is a structured proposal, not an LLM-generated or automatically executed workflow.

Recovery uses a separate invocation ID for each helper call and retains the same
host operation ID for deduplicating the underlying operation.

The task replay dialog also displays the current governed plan if one exists,
including the approval state, acceptance conditions and digest. This section
shows the current record independently of the historical replay slider. It is
read-only; review and approve using the separate administrator endpoint.

## Governance in 0.3

Set AGENTRELLIS_REQUESTS_PER_MINUTE to a positive integer to enable a
database-backed fixed-minute request budget (zero disables). Workspace credentials
share the same counter; admin credentials use a separate counter. A 429 response
includes Retry-After. This counts authenticated requests, including requests that
subsequently fail authorization or validation when they reach the dependency.
It is not an edge DDoS control, storage quota or rolling-window limiter.
Use an upstream proxy limiter and deployment capacity limits in production.

POST /v1/admin/api-keys/{key_id}/rotate with the appropriate bootstrap admin
credential to replace an active stored key. The response contains the new secret
once. Role, workspace and expiration remain unchanged. Old secrets are invalid
for subsequent authentication; already-authorized requests can finish.
Bootstrap key rotation is performed by the deployment operator.

For optional enterprise viewer tokens, supply AGENTRELLIS_OIDC_ISSUER,
AGENTRELLIS_OIDC_AUDIENCE, AGENTRELLIS_OIDC_KEY_FILE (pinned RSA public PEM,
at least 2048 bits) and AGENTRELLIS_OIDC_VIEWERS (JSON mapping issuer subject
to the public workspace UUID). Only signed RS256 access tokens of type at+jwt
with the configured issuer, audience and registered subject are accepted.
Token role claims never grant authority. Rotate the public key via deployment
configuration; multi-key JWKS discovery, browser login and SSO-provider acceptance
must be separately implemented and tested. Remove a mapping to revoke access.

For structured decisions, include decision_key and choice in memory.recorded
decision notes. For example decision_key storage.engine, choice postgres.
The conflicts endpoint reports distinct canonical choices for the same key and
includes source task, actor and sequence. Text differences remain advisory.
Agents and operators must agree on the canonical vocabulary; this is not
unrestricted natural-language contradiction detection.

## Durable integrity work

With the API and database running, start agentrellis-worker (included as a service
in Docker Compose). Queue using POST /v1/room/jobs with task_id and request_id.
Identical request IDs within a room return the existing job. Read status using
GET /v1/room/jobs/{job_id} and use MCP queue_integrity_check/get_recovery_job.
A job rechecks the stored chain; it can succeed with valid=false if tampering is
detected. The worker never emits outcome.verified, runs agent-supplied commands,
or replays external actions. Expired leases can be reclaimed after 60 seconds,
with at most three attempts and a bounded backoff. Use a managed process
supervisor and monitor the queue; only safe read-only work is currently supported.
