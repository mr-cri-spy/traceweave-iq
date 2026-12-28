# Deployment and distribution

AgenTrellis is self-hostable. The repository currently contains a FastAPI container, PostgreSQL Docker Compose configuration, CI, and a read-only source-bundle validation workflow.

**Distribution status:** there is currently no GitHub Actions workflow that publishes to PyPI or GHCR. The package and container release steps below are prerequisites for a future, separately reviewed publisher workflow; they are not automated today. Do not assume that creating a Git tag or GitHub Release will publish anything.

## Local PostgreSQL deployment

1. Copy .env.example to .env.
2. Generate independent high-entropy bootstrap tokens for normal tenant operations, verifier operations and tenant administration. Map them to tenant IDs in AGENTRELLIS_API_KEYS, AGENTRELLIS_VERIFIER_KEYS and AGENTRELLIS_ADMIN_KEYS. Keep admin tokens offline or in a secret manager; they can issue and revoke tenant keys.
3. Use the admin-only /v1/admin/api-keys endpoints to issue database-backed keys with explicit API/verifier/viewer roles and optional expiry. Copy the secret at creation time; it cannot be retrieved later.
4. Set a strong POSTGRES_PASSWORD.
5. Run docker compose up --build -d.
6. Check GET /health/ready and inspect GET /docs.

Do not expose the API directly to the public internet until TLS, rate limiting, monitoring, backups, key rotation and a security review are in place. Restrict database access to the application network. Keep .env out of version control.

## GitHub Actions CI

The CI workflow installs development dependencies, compiles the package, runs tests, lints, builds a wheel and smoke-tests the wheel in a clean environment. PostgreSQL integration exercises migrations, concurrent event writes, idempotent retries and hash-chain verification.

CI results are the release gate; do not bypass a failing check. See the release-readiness checklist for the recommended main branch rules and remaining repository controls.

## Source-bundle validation

When agentrellis-source.tar.xz changes, the source-bundle workflow validates archive paths and member types, extracts into the runner temporary directory, installs the package and runs compile, test, lint and wheel-build checks.

The source-bundle workflow has only contents: read permission, disables persisted checkout credentials and never commits or pushes to main. It is a validation job, not a source publication mechanism.

## Future Python package publishing

A separately reviewed release workflow may build and publish agentrellis-iq using PyPI Trusted Publishing (OIDC), not a long-lived PyPI password. Before enabling such a workflow:

- Confirm the package name is available and the project version matches the release tag.
- Configure a PyPI pending publisher for the exact owner, repository, workflow filename and pypi environment.
- Require an approved GitHub Release and successful CI before publishing.
- Verify the published wheel and source distribution in a clean environment.

Publishing to PyPI is effectively irreversible for a given version; corrections require a new version. Do not add publishing credentials as repository secrets when Trusted Publishing is available.

## Future container publishing

A separately reviewed workflow may publish a versioned container image to GHCR after a GitHub Release. Before enabling it, define the image namespace and visibility, attach provenance and an SBOM where practical, then test a clean pull and startup against PostgreSQL. No GHCR publication is currently configured by this repository.

## Public service deployment

GitHub hosts the source and CI; it does not run the FastAPI service. A public hosted API needs a separate application host and managed PostgreSQL database. Before enabling public signup or issuing customer credentials, implement and validate OIDC/organization identity, per-tenant quotas, rate limits, abuse protection, tested backups/restore drills, key rotation, operational alerting and an independent security review.

Do not use the developer-preview service as the sole audit control for regulated or sensitive workloads.
