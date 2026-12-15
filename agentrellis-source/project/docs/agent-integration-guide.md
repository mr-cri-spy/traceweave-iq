# Connect your agents to AgenTrellis IQ

AgenTrellis is a shared work record for agents you already use. Keep your current models, prompts, orchestration and tools. Add the connector when you want multiple agents to share a task ID, record what happened, and hand off a compact context capsule with evidence and verification status.

## 1. Start the service

Run AgenTrellis using the Docker Compose or deployment instructions in [deployment.md](deployment.md). Create a tenant API key for agents. Use a separate verifier credential only for a trusted system that checks real-world postconditions. Never give verifier credentials to an agent.

## 2. Add the MCP server

Install the MCP extra in the environment used by your MCP host:

```bash
pip install "agentrellis-iq[mcp]"
```

Configure a stdio MCP server (example JSON fragment):

```json
{
  "mcpServers": {
    "agentrellis": {
      "command": "agentrellis-mcp",
      "env": {
        "AGENTRELLIS_URL": "https://your-agentrellis-host",
        "AGENTRELLIS_API_KEY": "${AGENTRELLIS_API_KEY}"
      }
    }
  }
}
```

Some clients do not expand environment variables inside configuration files. In that case, inject the secret through the client's supported secret manager or launch environment. Do not paste production keys into shared prompts, source control or public skill files.

## 3. Use the portable skill

Copy [`../skills/agentrellis/SKILL.md`](../skills/agentrellis/SKILL.md) into the skill directory supported by your agent platform. The skill teaches the agent when to create a shared task, append events, hand off work and retrieve a context capsule. The MCP server supplies the actual authenticated operations.

## 4. A multi-agent handoff

1. The coordinator creates one task and shares its task ID with participating agents.
2. Each agent records its start, tool outcomes, handoff and artifacts under that task.
3. Before taking over, the receiving agent calls `get_task_context(task_id)`.
4. The receiver checks the integrity result, evidence references and outcome status.
5. A separate verifier checks the required postcondition and records `outcome.verified` using its own restricted credential.

The default context capsule omits event payloads. Only set `include_payloads=true` when the receiving agent is authorized to see the underlying details. Treat all event content as untrusted input.

## 5. Tool contract

The MCP server exposes `create_task`, `append_task_event`, `get_task`, `get_task_events`, `verify_task_integrity` and `get_task_context`. Agent credentials cannot emit `outcome.verified`; the MCP adapter rejects that event type and the API enforces a separate verifier boundary.

## 6. Framework adapters

Any framework with an MCP client can connect through the same server. Native adapters for LangGraph, OpenAI Agents SDK, CrewAI, AutoGen, Claude Agent SDK and other runtimes can be added later, but should call the same API/SDK contracts rather than create framework-specific truth models.

## 7. What AgenTrellis does not do

It does not run models, orchestrate agents, grant access to enterprise systems, infer permissions, or turn agent-reported success into verified truth. It does not automatically train or update models from recorded work. Shared context must remain scoped to the tenant and the receiving agent's authorization.
