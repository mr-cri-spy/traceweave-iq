# Contributing

Thanks for helping make agent operations more interoperable.

1. Open an issue describing the use case and expected behavior.
2. Keep changes small and add tests for new behavior.
3. Preserve tenant isolation and least-privilege boundaries.
4. Do not log prompts, secrets, tokens or raw personal data.
5. Run `pytest` and `ruff check .` before opening a pull request.
6. Document event schema changes and compatibility impact.

Adapters should map native runtime events to the AgenTrellis event vocabulary without claiming a task is verified unless an independent verifier confirms the outcome.


## Contributing agent integrations

AgenTrellis is designed to complement existing agent runtimes. New integrations should reuse the common task/event model and preserve tenant boundaries, idempotency, provenance and the separate verifier credential. Do not introduce a framework-specific definition of verified completion.

When contributing a skill or adapter:

- Include a small end-to-end example that can be run without a paid model provider where possible.
- Keep credentials out of prompts, checked-in configuration and test fixtures.
- Treat agent messages and imported task content as untrusted input.
- Keep event payloads minimal and avoid storing raw prompts or private documents by default.
- Add tests for tenant isolation, retries and the distinction between reported and verified outcomes.
- Document protocol versions and unsupported features accurately.
