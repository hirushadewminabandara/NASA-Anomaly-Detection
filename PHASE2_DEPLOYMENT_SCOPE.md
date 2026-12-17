# Phase 2 Deployment Scope — Tract 8 (deployment scaffold)

| Field | Value |
| --- | --- |
| Version | 1.0 |
| Date | 2026-12-17 |
| Status | Complete (scaffold; no daemon/cluster actions taken) |
| Scope | deploy/** + .github/workflows/** (new); parent §2.1 deployment row, §2.4 deployment diagram, §5.1 transport/security, §7.1 supply chain — awareness only |
| Working copy | E:\AI PROJECT\NASA |
| Normative language | MUST / MUST NOT / SHOULD per RFC 2119 |

## 1. Scope and purpose

A **scaffold-grade** deployment layer for ASTRA: Dockerfiles per service, a
local-dev docker-compose, minimal Kubernetes manifests, and a GitHub Actions
CI workflow. Everything is authored offline: **no Docker daemon was used, no
image was built, no kubectl command was run, no cluster was contacted, no
image was published, and no real secret exists anywhere** (D7/D8; honest
statement required by R8/AC10).

The scaffold is deliberately minimal relative to the parent architecture:
§2.1's deployment row names Kubernetes + Argo CD + KEDA +
Prometheus/Grafana + OpenTelemetry with a Slurm adapter, and §2.4's
production diagram includes WEBPODS, APIPODS, STREAM (Kafka/Flink/Schema
Registry/KEDA), BATCH (Argo/Spark), MASTWORK, GPU pools, and stateful
PostgreSQL/ClickHouse/Redis/S3/MLflow+LakeFS. **None of that cloud stack is
in this tract** — the scaffold covers the local/compose/K8s-minimal subset
the task defines (D1). §7.1's production container requirements (pinned base
digests, read-only root filesystem, SBOM, cosign signatures, Vault/KMS
secrets) are recorded as "what production needs" below, not implemented.

**Out of scope (explicit):**

- Real cluster apply, real registry publish, real cloud calls (D7).
- Real secrets of any kind; placeholders only (D8).
- Live IdP (the mock IdP image is dev-only, D4).
- Live catalog/MAST network in CI (D6/D7): the CI tests are offline; only
  dependency installation uses network.
- Root `.dockerignore` / per-service build contexts to tame context bloat
  (gap recorded in §4; root files are read-only in this tract, F3/F5).
- Docker build verification (no daemon; R8 honest statement in §5).

## 2. Design decisions

### D1 — Scope

Dockerfiles for each service (9 Python packages + web-bff + web-frontend +
optional mock-idp = 12), docker-compose.yml for local dev, Kubernetes
manifests (namespace, ConfigMap, placeholder Secret, 2 Deployments +
Services, integration Job, kustomization), GitHub Actions CI,
placeholders-only secrets. No real cloud, no registry publish, no kubectl
apply, no Docker build unless a daemon is available (none was — see §5).

### D2 — Base images / runtime versions

- **Python: `python:3.13-slim`.** Justification read from source: every
  pyproject requires `>=3.11`; **diffextract and integration cap at
  `<3.14`** (requires-python strings), so 3.13 satisfies all nine packages
  with one base image. Slim variant keeps images small; multi-stage builds
  keep build tooling out of the runtime stage.
- **Node: `node:20-alpine`.** Justification: **no `engines` field exists in
  any services/web package.json** (root, bff, frontend, e2e — verified);
  Node 20 LTS is the documented scaffold choice. Recorded gap: if a future
  package adds engines, align the base image.
- Multi-stage: Python images install with `pip install --prefix=/install`
  in the build stage and copy only `/install` + config into the runtime
  stage; web images run `npm ci` in the build stage (frontend adds
  `next build`) and copy node_modules + sources into the runtime stage.

### D3 — Build contexts

| Image | Context | Dockerfile | Notes |
| --- | --- | --- | --- |
| ingest | `services/ingest/rapid_replay_adapter` | `deploy/docker/ingest.Dockerfile` | standalone |
| crossmatch / triage / anomaly / diffextract / persistence / exoplanet / reporting | own service dir | `deploy/docker/<svc>.Dockerfile` | standalone |
| **integration** | **REPO ROOT** | `deploy/docker/integration.Dockerfile` | read-only pyproject pins Windows-absolute `file:///E:/AI%20PROJECT/NASA/services/...` path deps (diffextract, anomaly, crossmatch, triage); the image recreates that literal path under `/E:/AI PROJECT/NASA/services/` so pip resolves without editing the pyproject (F3). Production needs a monorepo-aware dependency strategy (published wheels or a build kit) — recorded gap. |
| web-bff / web-frontend | REPO ROOT | `deploy/docker/web-bff.Dockerfile`, `web-frontend.Dockerfile` | npm workspaces root is `services/web`; compose resolves `dockerfile` relative to the compose-file directory (Docker docs) with `context: ..`, so COPY paths are repo-root-relative. |
| mock-idp | REPO ROOT | `deploy/docker/mock-idp.Dockerfile` | dev-only OIDC mock; node: built-ins only (node:http/node:crypto, read from server.mjs) |

Compose build-context bloat (repo-root context includes
`services/web/node_modules` and the services' `.venv` trees) is a documented
gap — a root `.dockerignore` or per-service contexts are deferred (F3 makes
root files read-only here).

### D4 — Compose

`deploy/docker-compose.yml`: **web-bff** (host port
`${BFF_PORT:-4000}`, env from `services/web/bff/src/config.ts` key names:
`BFF_PORT` via `intEnv("BFF_PORT", 4000)`, `BFF_HOST`, `AUTH_MODE` dev|oidc,
`OIDC_ISSUER/CLIENT_ID/CLIENT_SECRET/REDIRECT_URI/SCOPES/ROLE_CLAIM/
ROLE_MAPPING_JSON`, `SESSION_COOKIE_SECURE`), **web-frontend**
(`${FRONTEND_PORT:-3000}`, HTTP healthcheck on `/` — Next.js serves it),
**mock-idp** (optional, `profiles: ["oidc"]`, `${MOCK_IDP_PORT:-4100}`,
healthcheck on `/.well-known/openid-configuration` — the exact URL
playwright.config.ts probes). All env values are `${VAR:-default}`
placeholders; **no real secrets**. Named volume `astra-persistence-data`
is defined for the future persistence wiring (SQLite file;
`services/persistence/config.example.yaml` `database.path: persistence.sqlite3`);
persistence is a LIBRARY in this scaffold — no server process mounts it yet.
**No BFF healthcheck**: the BFF has no `/health` route (grep of `bff/src`
clean — recorded gap R9, not fixed because siblings are read-only).
Postgres is deferred: the scaffold store is SQLite; the Postgres migration
path is a future tract (PHASE2_PERSISTENCE_SCOPE D1/D9 precedent).

### D5 — Kubernetes

`deploy/k8s/`: namespace `astra`; ConfigMap `astra-config` (non-secret env,
key names matching config.ts / PHASE2_OIDC_SCOPE.md D2); Secret
`astra-secrets.example` (**placeholders only** — `OIDC_CLIENT_SECRET:
<replace-me>`; production = Vault/KMS per §7.1); Deployment+Service
`web-bff` (containerPort 4000, **TCP socket probes** — no `/health` exists,
gap recorded; placeholder resources); Deployment+Service `web-frontend`
(containerPort 3000, HTTP GET `/` probes); Job `integration-harness`
(`python -m integration --config /app/config.example.yaml` — entry read from
services/integration/README.md; restartPolicy Never); `kustomization.yaml`
(documented apply order; **kubectl was NOT run**). Images are placeholders
(`astra/<name>:local`) — no registry publish in this tract, so an apply
would ImagePullBackOff until images are built/pushed (documented, not
hidden). Resource values are placeholders, not load-tested.

### D6 — CI

`.github/workflows/ci.yml`: triggers push + pull_request on `main`;
concurrency group per ref with cancel-in-progress (D9); `permissions:
contents: read`; **no secrets**. Job `python`: matrix over the 9 packages
(ingest/rapid_replay_adapter, crossmatch, triage, anomaly, diffextract,
persistence, exoplanet, reporting, integration), each
`uv sync --extra dev` + `uv run --extra dev pytest -q` in its own
working directory via `astral-sh/setup-uv@v6` (built-in cache). uv resolves
Python per package (diffextract/integration `<3.14` → 3.13); exoplanet
numpy, reporting/integration PyYAML, diffextract FITS fixtures — all
installed by uv sync from each package's own pyproject/lock. integration's
`file://` sibling deps resolve inside the checkout. Job `web`:
`npm ci` + `npm run test` in `services/web` (root script = bff + frontend
vitest; e2e NOT included) via `actions/setup-node@v4` (node 20, npm cache).
**e2e job EXCLUDED by choice** (disclosed): the Playwright suite is offline,
but `playwright install chromium` downloads browsers and the suite needs the
three webServers (mock-idp 4100 / BFF 4000 / frontend 3000 per
playwright.config.ts); a commented job body documents how to enable it.
"no network at test time" applies to the TESTS; dependency install needs
network — fine per the task note.

### D7 — What is NOT done

No real cluster applied; no real secrets; no live IdP; no image publish;
**no Docker build** (no daemon in this environment — see §5); no live
catalog/MAST network in CI; no Argo CD / KEDA / Prometheus / Grafana /
OpenTelemetry / Slurm adapter (§2.1 production row — future tracts); no
PostgreSQL/ClickHouse/Redis/S3/MLflow/LakeFS (§2.4 stateful services — the
scaffold store is SQLite); no TLS ingress/WAF/rate limiter (§2.4 EDGE); no
SBOM/cosign/pinned digests/read-only rootfs (§7.1 production container
requirements — recorded, not implemented); no `.dockerignore`.

### D8 — Secrets hygiene

Placeholders only. The secret-scrubber-safe shapes are used throughout:
compose env uses `${VAR:-default}` interpolation (colon form, never
`NAME=*** k8s Secret uses YAML colon form
(`OIDC_CLIENT_SECRET: <replace-me>`), and no file contains a
`<SECRETISH_NAME>=<literal-value>` pattern. Bytes were verified after write
(grep for mask artifacts — see §5).

### D9 — Guardrails

CI concurrency (`ci-${{ github.ref }}`, cancel-in-progress) + branch filters
(push/PR on main only). Known drift noted, NOT fixed here: the root README
Status embeds a stale "698 total" test count (current: 1,064 across 10
packages after persistence/exoplanet/reporting) — Tract 9 should drop the
live counter or point at COMPLETION_STATUS.md. Root README is read-only in
both phases of this tract (F5). The 2 uncovered web artifacts
(`services/web/frontend/next-env.d.ts`, `tsconfig.tsbuildinfo`) remain
uncovered by .gitignore — flagged again for Tract 9 / a human .gitignore
cleanup (F4: .gitignore not modified here).

## 3. Facts read from source (never guessed — E2)

| Fact | Value | Source |
| --- | --- | --- |
| BFF port env + default | `BFF_PORT`, default 4000 | `services/web/bff/src/config.ts` (`intEnv("BFF_PORT", 4000)`) |
| BFF env keys | AUTH_MODE, BFF_HOST, CORS_ORIGINS, DEV_USER, MOCK_DATA_DIR, NODE_ENV, OIDC_CLIENT_ID, OIDC_CLIENT_SECRET, OIDC_ISSUER, OIDC_REDIRECT_URI, OIDC_ROLE_CLAIM, OIDC_ROLE_MAPPING_JSON, OIDC_SCOPES, POST_LOGIN_PATH, SESSION_COOKIE_SECURE | grep of `process.env.*` in `bff/src` |
| BFF start command | `tsx src/server.ts` (no build step) | `services/web/bff/package.json` scripts.start |
| Frontend ports | dev `next dev -p 3000`; start `next start -p 3000`; build `next build` | `services/web/frontend/package.json` |
| Web test script | root `npm run test` = bff && frontend vitest (e2e separate) | `services/web/package.json` |
| Node engines | ABSENT in all four web package.json files | verified by grep |
| npm lockfile | present (`services/web/package-lock.json`, 249,978 B) → `npm ci` valid | ls |
| mock-idp | `MOCK_IDP_PORT ?? 4100`; `MOCK_IDP_CLIENT_ID ?? "astra-bff"`; node: built-ins only | `services/web/e2e/mock-idp/server.mjs` |
| e2e webServers | mock-idp 4100 (`/.well-known/openid-configuration`), BFF 4000 (oidc mode), frontend 3000 (dev) | `services/web/e2e/playwright.config.ts` |
| BFF health route | NONE (no /health in bff/src) | grep (clean) → TCP probe + gap recorded |
| Python consoles scripts | crossmatch, triage, anomaly, diffextract, persistence, exoplanet, reporting | each pyproject `[project.scripts]` |
| ingest entry | `python -m rapid_replay_adapter` (no console script) | ingest README run commands |
| integration entry | `python -m integration --config config.example.yaml` (no console script) | integration README run commands |
| integration path deps | diffextract, anomaly, crossmatch, triage via Windows-absolute `file:///E:/AI%20PROJECT/NASA/services/...` | `services/integration/pyproject.toml` |
| requires-python | all `>=3.11`; diffextract + integration `>=3.11,<3.14` | each pyproject |
| persistence store | SQLite `persistence.sqlite3` + migrations dir + pragmas | `services/persistence/config.example.yaml` |
| OIDC env contract | OIDC_ISSUER, OIDC_CLIENT_ID, OIDC_CLIENT_SECRET, OIDC_REDIRECT_URI (default `http://localhost:4000/api/v1/auth/callback`), OIDC_SCOPES, OIDC_ROLE_CLAIM, OIDC_ROLE_MAPPING_JSON | PHASE2_OIDC_SCOPE.md D2 + config.ts |
| config.example.yaml | present in all 9 Python services | ls |

## 4. Gaps recorded (not fixed — F3/F4/F5 keep siblings + root read-only)

- **No BFF `/health` endpoint** → TCP socket probes in K8s, no compose
  healthcheck. Production health surface would be `/api/v1/dashboard/summary`
  (§5.2) but it requires auth; adding an unauthenticated `/health` (or a
  k8s-native probe strategy) is a future tract. Siblings are read-only here.
- **No `engines` field** in web package.json files → node:20-alpine chosen
  as LTS scaffold baseline; align when engines are declared.
- **integration Windows-absolute `file://` deps** → image recreates the
  literal path under `/E:/...`; production needs a monorepo-aware build.
- **Repo-root build context bloat** (node_modules/.venv inside context; a
  `du` of services/web/node_modules timed out at 120 s) → root
  `.dockerignore` or per-service contexts deferred (root read-only here).
- **Stale root README test count** ("698 total" vs 1,064 current) → Tract 9.
- **2 uncovered web artifacts** (next-env.d.ts, tsconfig.tsbuildinfo) →
  .gitignore cleanup for a human/Tract 9 (F4).
- **Image placeholders** (`astra/<name>:local`) → no registry publish in
  this tract; an apply would ImagePullBackOff until images are built/pushed.
- **Placeholder resource values** → not load-tested; §2.1 workload profiles
  (0.317 alerts/s baseline, 10k/s load-test target) are for the production
  sizing tract, not the scaffold.

### Post-queue update (2026-12-17 cleanup session)

Four gaps above are now closed by the post-queue cleanup session (each fix
verified by its own test run; see COMPLETION_STATUS.md section 6.12 and the
per-service TODO ledgers):

- **BFF `/health`**: added (`src/routes/health.ts`, unauthenticated - outside
  the /api/v1/* auth hook); K8s probes switched TCP -> HTTP `/health`;
  compose healthcheck added.
- **`engines` field**: declared `node >= 20` in all four web package.json
  files (matches the node:20-alpine scaffold baseline + CI node-version).
- **integration Windows-absolute `file://` deps**: replaced with portable
  `[tool.uv.sources]` relative paths (commit 9a1b58bd); the Dockerfile now
  installs the five packages under `/build/services` with pinned uv.
- **2 uncovered web artifacts + `.ruff_cache/`**: added to root .gitignore.

Still open (human/future tract): build-context bloat (root .dockerignore),
image registry publish, placeholder resource values, stale root README test
count (root README is edited only for a Status pointer, Phase 2, if needed).

## 5. Honest execution statement (R8/AC10)

- **Docker: NOT run.** No daemon was available/used in this environment; no
  image was built; no build claim is made. Dockerfile validity is by
  construction (valid instruction syntax, paths verified against the repo
  layout) + YAML/text validation only.
- **kubectl: NOT run.** No cluster exists; manifests are parse-validated
  only (`deploy/validate.py`, PyYAML safe_load/safe_load_all).
- **compose: NOT run.** `docker compose config` was not executed (no
  daemon); the file is parse-validated and its paths/shapes verified
  against the documented resolution rules (dockerfile relative to the
  compose-file directory — Docker docs; context relative to the compose
  file).
- **YAML validation: RUN** — every deploy/** and .github/workflows/** YAML
  parses with yaml.safe_load / safe_load_all (output in the tract report).
- **Secrets grep: RUN** — post-write byte verification found no
  scrubber-mask artifacts and no literal secret values (placeholders only).

## 6. References

- ASTRA_Implementation_Architecture.md §2.1 (deployment row), §2.4
  (deployment diagram), §2.9 (report state machine — the integration Job
  exercises the harness, not the state machine), §4.2 provenance
  ownership note (code_commit/container_digest zero placeholders until a
  deployment pipeline exists — this tract is the first scaffold of one),
  §5.1 (transport/security), §7.1 (versioned supply chain — production
  container requirements).
- PHASE2_OIDC_SCOPE.md D2 (OIDC env contract).
- PHASE2_PERSISTENCE_SCOPE.md D1/D9 (SQLite scaffold store; Postgres
  migration path deferred).
- PHASE2_LIVE_CATALOG_SCOPE.md (live catalog adapters — CI stays offline;
  live mode is opt-in per-catalog config, never wired into CI).
- Per-service pyproject.toml / README.md / config.example.yaml (facts table
  §3).