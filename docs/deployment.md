# Deployment and distribution

AgenTrellis is self-hostable. The current source includes a FastAPI container, PostgreSQL Docker Compose configuration, GitHub Actions CI, and tagged-release workflows for PyPI and GHCR. The repository must contain the complete source tree before these workflows can be used by external contributors.

## Local PostgreSQL deployment

1. Copy `.env.example` to `.env`.
2. Generate independent high-entropy bootstrap tokens for normal tenant operations, verifier operations and tenant administration. Map them to tenant IDs in `AGENTRELLIS_API_KEYS`, `AGENTRELLIS_VERIFIER_KEYS` and `AGENTRELLIS_ADMIN_KEYS`. Keep admin tokens offline or in a secret manager; they can issue and revoke tenant keys.
3. Use the admin-only `/v1/admin/api-keys` endpoints to issue database-backed keys with explicit API/verifier roles and optional expiry. Copy the secret at creation time; it cannot be retrieved later.
4. Set a strong `POSTGRES_PASSWORD`.
5. Run `docker compose up --build -d`.
6. Check `GET /health/ready` and inspect `GET /docs`.

Do not expose the API directly to the public internet until TLS, rate limiting, monitoring, backups, key rotation and a security review are in place. Restrict database access to the application network. Keep `.env` out of version control.

## GitHub Actions CI

The CI workflow installs the development dependencies, compiles the package, runs the automated tests, runs Ruff, builds a wheel and installs that wheel. CI results are the release gate; do not bypass a failing check.

## Publishing a Python package

The tagged release workflow builds the Python distribution and uses PyPI Trusted Publishing (OIDC), not a long-lived PyPI password. Before the first release, configure a PyPI pending publisher with:

- Owner: the GitHub repository owner
- Repository: the published repository name
- Workflow: `release.yml`
- Environment: `pypi`

The package name is `agentrellis-iq`. Confirm that the name is available and that the package metadata and release tag version agree before publishing. Publishing is irreversible on PyPI; cut a new patch version for corrections.

## Publishing a container image

A GitHub Release triggers the same workflow to publish a versioned image and `latest` tag to GHCR. The intended image namespace is derived from `github.repository`. After publication, verify the package visibility in GitHub Packages and test a clean pull and startup against PostgreSQL before advertising it to users.

## Public service deployment

GitHub hosts the source and release automation; it does not run the FastAPI service. A public hosted API needs a separate application host and managed PostgreSQL database. Before enabling public signup or issuing tenant credentials, implement and validate OIDC/organization identity, per-tenant quotas, rate limits, abuse protection, backups/restore drills, key rotation, operational alerting and a security review. Do not use the developer-preview service as the sole audit control for regulated or sensitive workloads.
