# Security Policy

AgenTrellis IQ is an early developer preview. Do not submit production secrets, personal data, customer records or private prompts in issues.

## Reporting a vulnerability

Please do not open a public issue for an exploitable vulnerability. Contact maintainers privately through GitHub Security Advisories once the public repository is established. Include affected versions, impact, reproduction steps and a suggested mitigation when possible.

## Current security boundaries

- Tenant identity comes from configured bearer credentials, not request payloads.
- Verifier credentials are separate from ordinary API credentials and are restricted to appending `outcome.verified`; they cannot create, list or read tasks, or append ordinary events.
- Event history is append-only through the API and hash chained.
- Hash chaining is tamper-evident, not a substitute for external immutable anchoring.
- Admin audit export and stored-chain verification are implemented, but do not authenticate remote evidence or protect against privileged database rewriting.
- CSV audit exports neutralize formula-like text values from user-controlled fields; JSON exports preserve original values.
- TLS, key rotation, rate limiting, OIDC, tested backups/restores and an independent security review are required before sensitive production use.
