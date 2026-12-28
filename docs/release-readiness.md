# Release-readiness checklist

This checklist separates verified repository capabilities from controls that must be configured or validated before a public production release.

## GitHub repository controls

- [ ] Protect main with a branch ruleset or branch-protection rule.
- [ ] Require pull requests for changes to main; disable force pushes and branch deletion.
- [ ] Require all three CI checks before merge:
  - test (3.11)
  - test (3.12)
  - postgres-integration
- [ ] Restrict ruleset bypass to a documented break-glass path.
- [ ] Keep GitHub Actions GITHUB_TOKEN permissions at the minimum needed. Workflows that only validate source should use read-only permissions and persist-credentials: false.
- [ ] Review every workflow that executes repository-controlled code before granting write permissions or exposing secrets.

**Last repository audit (17 December 2026):** GitHub reported that main was not protected and that no required status checks were configured. Re-check the live settings before treating this as resolved.

## Distribution and release

- [ ] Create and review a dedicated release workflow; none is currently present.
- [ ] Configure PyPI Trusted Publishing for the exact repository, workflow and environment before enabling package publication.
- [ ] Configure GHCR package visibility and a versioned image policy before enabling container publication.
- [ ] Ensure release tags match pyproject.toml and agentrellis version metadata.
- [ ] Generate and retain build provenance and an SBOM for release artifacts.
- [ ] Verify wheel installation and container startup from clean environments.

No PyPI or GHCR publication is performed by the current repository workflows.

## Production security and operations

- [ ] Implement OIDC/SSO and a real human identity/authorization model; workspace membership records are metadata only.
- [ ] Implement key rotation, rate limiting, tenant quotas and abuse controls.
- [ ] Decide how signed event envelopes and signing-key rotation will work.
- [ ] Anchor hash-chain heads in an external immutable system if stronger tamper resistance is required.
- [ ] Define evidence issuer identity and independent evidence verification; a stored hash chain does not prove that remote evidence is authentic.
- [ ] Validate TLS, secret management, network isolation and database access policy.
- [ ] Exercise backups and restore drills; define retention and disaster recovery objectives.
- [ ] Add monitoring, alerting, migration rollback guidance and incident runbooks.
- [ ] Complete independent threat modeling, penetration testing and privacy review.
- [ ] Perform live staging acceptance for desktop/mobile dashboard, APIs, tenant isolation and database migrations.

## Scope boundary

AgenTrellis is an evidence-first task record and interoperability layer. It is not an agent runtime, model gateway, compliance certification or proof that an agent's claims are true. Production approval must be based on the deployment's actual controls and evidence, not the presence of the dashboard or hash chain alone.

## 0.2 developer-preview validation

The repository includes read-only viewer credentials, digest-bound administrator
approval for typed plans, project isolation, room memory and replay. The CI
workflow builds and retains wheels and checks a fresh non-root container startup.
These checks do not establish security certification. The existing membership
roles still do not enforce per-person or per-document authorization.

Remaining deployment work includes OIDC, independently authenticated evidence
issuers, abuse protection, a reviewed publishing environment and a hosted pilot
with monitoring, backups, restoration and independent security assessment.

The live protocol acceptance test (`tests/test_protocol.py`) creates a temporary
SQLite database, migrates it, starts an isolated HTTP service and exercises two
separate MCP processes. It checks explicit plan approval, cross-client memory,
viewer replay and rejection of viewer writes. No real customer data or remote
model calls are involved.
