# ASTRA Deployment Scaffold (Phase 2 Tract 8)

Scaffold-grade deployment layer: Dockerfiles per service, a local-dev
docker-compose, minimal Kubernetes manifests, and GitHub Actions CI. The
decision record is `PHASE2_DEPLOYMENT_SCOPE.md` at the repo root (D1-D9).

**Honest status: nothing here was built, applied, or run.** No Docker daemon
was available (no image was built), no cluster exists (no kubectl was run),
and no real secret exists anywhere — placeholders only (scope note D7/D8, §5).
Validation performed: every YAML parses (`python deploy/validate.py`), paths
and entrypoints were read from source (scope note §3 facts table).

## Layout

```
deploy/
  README.md                  this file
  validate.py                YAML parse validation (PyYAML; offline)
  docker/
    ingest.Dockerfile        context: services/ingest/rapid_replay_adapter
    crossmatch.Dockerfile    context: own service dir (same pattern)
    triage.Dockerfile
    anomaly.Dockerfile
    diffextract.Dockerfile
    persistence.Dockerfile
    exoplanet.Dockerfile
    reporting.Dockerfile
    integration.Dockerfile   context: REPO ROOT (uv-sources sibling path deps)
    web-bff.Dockerfile       context: REPO ROOT (npm workspaces)
    web-frontend.Dockerfile  context: REPO ROOT (npm ci + next build)
    mock-idp.Dockerfile      context: REPO ROOT (dev-only OIDC mock)
  docker-compose.yml         web-bff + web-frontend + mock-idp (profile "oidc")
  k8s/
    namespace.yaml           namespace astra
    configmap.yaml           astra-config (non-secret env)
    secrets.example.yaml     astra-secrets (PLACEHOLDERS ONLY)
    web-bff-deployment.yaml      Deployment + Service (HTTP /health probes)
    web-frontend-deployment.yaml Deployment + Service (HTTP probes)
    integration-job.yaml     Job: python -m integration (once)
    kustomization.yaml       apply order (NOT applied)
.github/
  workflows/
    ci.yml                   9-package python matrix + web job (no secrets)
```

## Build contexts (R1/AC3)

Standalone Python packages build from their own directory:

```bash
docker build -f deploy/docker/crossmatch.Dockerfile services/crossmatch
```

**integration builds from the REPO ROOT** — its pyproject declares the four
sibling services via `[tool.uv.sources]` relative paths (portable on any OS;
the earlier Windows-absolute `file:///E:/...` direct references broke
non-Windows `uv sync` in CI and were replaced 2026-12-17), so the Dockerfile
places the five packages under `/build/services/` — the layout the relative
resolution expects — and installs them together with a pinned uv:

```bash
docker build -f deploy/docker/integration.Dockerfile .
```

The web images build from the REPO ROOT (npm workspaces root is
`services/web`; the compose file resolves `dockerfile` relative to its own
directory and `context: ..`, so COPY paths are repo-root-relative):

```bash
docker build -f deploy/docker/web-bff.Dockerfile .
docker build -f deploy/docker/web-frontend.Dockerfile .
docker build -f deploy/docker/mock-idp.Dockerfile .
```

Base images: `python:3.13-slim` (all pyprojects require >=3.11; diffextract
and integration cap at <3.14) and `node:20-alpine` (no `engines` field exists
in any web package.json — recorded gap). Runtime stages are non-root
(`USER nobody` / node image's `node` user); no secrets are baked in.

Context-bloat caveat (documented gap): the repo-root context includes
`services/web/node_modules` and the services' `.venv` trees; a root
`.dockerignore` or per-service contexts are deferred (root files are
read-only in this tract).

## Compose (local dev)

```bash
cd deploy
docker compose up --build                # web-bff :4000 + web-frontend :3000
docker compose --profile oidc up --build # adds mock-idp :4100 (dev OIDC)
```

- Ports are host-mappable via `BFF_PORT` / `FRONTEND_PORT` / `MOCK_IDP_PORT`
  env (defaults 4000 / 3000 / 4100 — confirmed from config.ts, package.json,
  and server.mjs; never guessed).
- Every env value is a `${VAR:-default}` placeholder; `OIDC_CLIENT_SECRET`
  defaults to empty. Set real values only in an uncommitted `.env`.
- Healthchecks: BFF (HTTP `GET /health`), frontend (HTTP `/`), and mock-idp
  (HTTP `/.well-known/openid-configuration`). The BFF `/health` route is
  unauthenticated (it lives outside the /api/v1/* auth preHandler;
  `services/web/bff/src/routes/health.ts`, added in the post-queue cleanup
  2026-12-17), which closes the former "no /health" gap (scope note §4).
- The named volume `astra-persistence-data` is defined for the future
  persistence wiring (SQLite; `database.path: persistence.sqlite3` in
  services/persistence/config.example.yaml). persistence is a library in this
  scaffold — nothing mounts it yet.
- Postgres is deferred: the scaffold store is SQLite (Postgres migration is
  a future tract, PHASE2_PERSISTENCE_SCOPE D1/D9 precedent).

## Kubernetes (documented, NOT run)

```bash
# NOT RUN in this tract - no cluster exists (honest statement, scope note §5).
kubectl apply -k deploy/k8s
```

Images are placeholders (`astra/<name>:local`): no registry publish in this
tract, so an apply would ImagePullBackOff until images are built and pushed.
Probes: web-bff HTTP GET `/health` :4000 (unauthenticated route added in the post-queue cleanup);
web-frontend HTTP GET `/` :3000. Resource requests/limits are placeholder
values, not load-tested. The integration Job runs
`python -m integration --config /app/config.example.yaml` once
(restartPolicy Never); it does NOT run pytest (tests are CI's business).

## CI (.github/workflows/ci.yml)

- Triggers: push + pull_request on `main`; concurrency group per ref
  (cancel-in-progress); `permissions: contents: read`; **no secrets**.
- `python` job: matrix over the 9 packages — each does `uv sync --extra dev`
  + `uv run --extra dev pytest -q` in its own directory
  (astral-sh/setup-uv@v10.4.2, built-in cache; setup-uv has no v10 major
  tag, so the exact stable tag is pinned). uv resolves Python per package
  (diffextract/integration <3.14 → 3.13). integration's sibling deps resolve
  inside the checkout via `[tool.uv.sources]` relative paths (portable on
  every runner).
- integration-only prerequisite steps (conditional on the matrix entry):
  `npm ci` in `services/web` (the harness validates the §4.5 record with zod
  via tsx from `services/web/node_modules`) + `uv sync` in
  `services/ingest/rapid_replay_adapter` (test_adapter_entry runs the adapter
  from its own venv). The suite skips loudly (R9) when they are absent.
- `web` job: `npm ci` + `npm run test` in `services/web` (root script = bff +
  frontend vitest; e2e NOT included) via actions/setup-node@v7 (node 20, npm
  cache). checkout is @v7 throughout (Node-24 action runtime; the v4/v6
  majors trigger the runners' Node-20 deprecation warning).
- **e2e excluded by choice** (disclosed): the Playwright suite is offline,
  but `playwright install chromium` downloads browsers and the suite needs
  the three webServers (4100/4000/3000). A commented job body shows how to
  enable it. "no network at test time" applies to the TESTS; dependency
  install uses network — fine.

## What is NOT runnable offline / without more (R11)

- `docker build` / `docker compose up` need a Docker daemon (none was used
  here; no build claims are made).
- `kubectl apply` needs a cluster + built/pushed images (neither exists).
- CI needs GitHub Actions runners + network for dependency install.
- The mock-idp is a dev-only OIDC mock — production needs a real IdP (§5.1).
- Production container requirements per §7.1 (pinned base digests, read-only
  rootfs, SBOM, cosign signatures, Vault/KMS secrets) are recorded, not
  implemented.