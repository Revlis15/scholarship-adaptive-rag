# Deployment design (ADR-002, $0/month) — not deployed

ADR-002 (`INFRA_ADR002_ZERO_COST_BETA_20261028`) supersedes ADR-001 for the current phase.
**Nothing is deployed in M0–M1** (STAGING-01: CI artefacts only). This page records how the
code is arranged so later stages change adapters and configuration, not the RAG core.

| ADR-002 | Target | How the code prepares for it | Gate before activation |
|---|---|---|---|
| AD2-02 | GitHub Free private + Actions | `ci.yml`: hygiene guard, ruff, mypy, pytest, smoke, gitleaks | done in M0 |
| AD2-04 | Render Free, FastAPI | `sarag.app` is the only layer reading env (`Settings.from_env`); a future `sarag.app.http` will reuse `bootstrap.build_container()`. No model weights in the service (AD2-10). | STAGING-02 health-only after host-account confirmation |
| AD2-05 | Neon Free Postgres + pgvector | Repositories are ports (`ParserRunRepository`, registry, chunk store); in-memory adapters now, Postgres adapters later with migrations. | F4/DB decisions, sizing vs 1 GB |
| AD2-06 | Neon Object Storage (S3-compatible) | `ArtifactStorePort` + `SARAG_ARTIFACT_BACKEND`; immutable, content-addressed refs (`artifact://sha256/<hex>`). | verify availability on the account |
| AD2-03/07 | Netlify Free Next.js BFF + Google OIDC (≤10 invitees) | Out of scope; core is API-agnostic. | UI stage approval, auth/CSRF tests |
| AD2-11 | No always-on worker | Ingestion/index build are CLI commands run by the owner. | — |
| AD2-15 | No billing | No paid service, no domain, no keys in repo. | owner rule |

Environment variables (names only, see `.env.example`): `SARAG_ENV`, `SARAG_FIXTURES_DIR`,
`SARAG_ARTIFACT_BACKEND`, `SARAG_ARTIFACT_STORE_DIR`. Secrets for later stages go to the
host's secret store or GitHub Actions secrets, never to git.
