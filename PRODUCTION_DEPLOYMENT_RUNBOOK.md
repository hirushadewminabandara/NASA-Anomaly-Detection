# ASTRA Production Deployment Runbook

Status: **NOT EXECUTED.** No Kubernetes cluster, no container registry, no
Docker daemon, and no real OIDC IdP were available or used while writing this
runbook. Every step below is a procedure to follow, not a verified result.
The deployment scaffold itself (`deploy/`) was validated by construction +
YAML/text checks only (see `PHASE2_DEPLOYMENT_SCOPE.md` §5).

## 0. Prerequisites

- A Kubernetes cluster (>= 1.27) with `kubectl` + `kustomize` configured.
- A container registry (GHCR, ECR, GCR, …) with push credentials.
- A Docker daemon (or buildkit) on the build host.
- A TLS ingress controller + certificates for the web frontend / BFF.
- A real OIDC IdP (Keycloak, Auth0, …) — the bundled `mock-idp` is DEV ONLY.
- Node `>= 20` (declared via `engines` in all four web package.json files).
- Python `>= 3.11` for the service images (all use `python:3.13-slim`).

## 1. Build & push images

Each service image is under `deploy/docker/<name>.Dockerfile`. Build context
is the **repo root** (the Dockerfiles copy across `services/`); `dockerfile`
paths in compose are relative to `deploy/`.

```bash
# from repo root; TAG = your registry tag
for svc in ingest crossmatch triage anomaly diffextract persistence exoplanet reporting; do
  docker build -f deploy/docker/${svc}.Dockerfile -t <registry>/astra-${svc}:${TAG} .
  docker push <registry>/astra-${svc}:${TAG>
done
# web images (npm workspaces; no build step for BFF, `next build` for frontend)
docker build -f deploy/docker/web-bff.Dockerfile      -t <registry>/astra-web-bff:${TAG} .
docker build -f deploy/docker/web-frontend.Dockerfile -t <registry>/astra-web-frontend:${TAG} .
```

Notes:
- The **integration** image (`deploy/docker/integration.Dockerfile`) installs
  the five sibling packages under `/build/services` with pinned uv — it does
  NOT use the old Windows-absolute `file:///E:/...` paths (fixed in commit
  `9a1b58bd`). See `PHASE2_DEPLOYMENT_SCOPE.md` §4 post-queue update.
- Images run as **non-root** (`USER nobody` / `node`); no secrets are baked in
  (D8) — everything is injected at runtime via env / secrets.
- Replace the `astra/<name>:local` placeholders in the manifests with your
  registry tags before applying (they ImagePullBackOff otherwise).

## 2. Kubernetes apply

```bash
# namespace + configmap + secrets example + workloads (kustomize)
kubectl apply -k deploy/k8s/
```

- `deploy/k8s/namespace.yaml` — the `astra` namespace.
- `deploy/k8s/configmap.yaml` — non-secret config (env key names match
  `services/web/bff/src/config.ts` + the services' `config.example.yaml`).
- `deploy/k8s/secrets.example.yaml` — **placeholder only**; create real
  secrets out-of-band (`kubectl create secret ...` or a sealed-secrets /
  external-secrets provider). Never commit real secret values.
- `web-bff-deployment.yaml` / `web-frontend-deployment.yaml` — the web
  workloads. Liveness + readiness probes now use **HTTP `GET /health`** on the
  BFF (the unauthenticated `/health` route added in the post-queue cleanup;
  `services/web/bff/src/routes/health.ts`). Previously TCP-socket-only.
- `integration-job.yaml` — the batch integration job.
- `kustomization.yaml` — ties the resources together.

Verify: `kubectl -n astra get pods,svc,deploy` and
`kubectl -n astra rollout status deploy/astra-web-bff`.

## 3. OIDC IdP setup (Keycloak / Auth0 example)

The BFF speaks Authorization Code + PKCE (`PHASE2_OIDC_SCOPE.md`). Register a
confidential client:

- **Redirect URI:** `https://<astra-host>/api/v1/auth/callback`
  (must match `OIDC_REDIRECT_URI`).
- **Scopes:** `openid profile email` (+ any app-specific scopes).
- **Role claim:** the IdP must emit a roles claim; map it via
  `OIDC_ROLE_CLAIM` (default `roles`) and `OIDC_ROLE_MAPPING_JSON` to the app
  roles: `operator`, `reviewer`, `pi_admin`, `read_only`. Unknown roles are
  ignored (never elevated); `read_only` cannot POST review actions (403
  `REVIEW_ROLE_REQUIRED`).
- Env (BFF): `AUTH_MODE=oidc`, `OIDC_ISSUER`, `OIDC_CLIENT_ID`,
  `OIDC_CLIENT_SECRET` (secret), `OIDC_REDIRECT_URI`, `OIDC_SCOPES`,
  `OIDC_ROLE_CLAIM`, `OIDC_ROLE_MAPPING_JSON`, `SESSION_COOKIE_SECURE=true`
  (behind TLS).

Keycloak: create client → confidential access → valid redirect URIs → add the
roles claim mapper. Auth0: create a regular web app → allow the callback URL →
add a roles rule/action. **No real IdP was contacted while writing this.**

## 4. Session persistence (REQUIRED change for multi-replica — NOT implemented)

The BFF session store is **in-memory** (single-replica). For multi-replica or
rolling deploys, sessions must move to a shared store (e.g. Redis) or the BFF
must run with sticky sessions / a single replica. **This is recorded as a
required change and is NOT implemented** — do not scale `web-bff` replicas
until a shared session store lands, or logins will flap across replicas.

## 5. Postgres migration path (persistence is SQLite — outline only, no code)

The persistence service scaffold uses **SQLite**. For production, migrate to
Postgres. Outline (no migration code written here):

- **Type mappings:** SQLite `INTEGER` → Postgres `BIGINT`/`INTEGER`;
  `REAL` → `DOUBLE PRECISION`; `TEXT` → `TEXT`; `BLOB` → `BYTEA`;
  `TIMESTAMP` (stored as ISO text) → `TIMESTAMPTZ`; boolean-as-int → `BOOLEAN`.
- **Steps:** (1) stand up Postgres + a migration tool (Alembic); (2) port the
  9-table schema + 4 append-only triggers from
  `services/persistence/migrations/` to Postgres DDL (triggers → PL/pgSQL
  functions); (3) swap the SQLAlchemy/DB URL + driver; (4) backfill from
  SQLite if existing data must be kept; (5) re-run the persistence test suite
  against Postgres. **Not executed** — no Postgres was available.

## 6. Observability, backups, security checklist

- **Observability:** expose service metrics (each service has a health/metrics
  surface); scrape with Prometheus; alert on integration-job failures + BFF
  5xx + probe failures. (Scaffold: wiring is a future tract.)
- **Backups:** the persistence DB (SQLite file → Postgres) + the audit hash
  chain; snapshot before migrations; test restores.
- **Security:** TLS everywhere (`SESSION_COOKIE_SECURE=true`); no secrets in
  images or git (env / secrets only); non-root containers; least-privilege
  RBAC; rotate `OIDC_CLIENT_SECRET`; keep `mock-idp` OUT of production.

## 7. NOT EXECUTED statement

No cluster was available, so **no manifests were applied**; no registry, so
**no images were built or pushed**; no Docker daemon, so **no image build was
verified at runtime** (validity is by construction + YAML/text validation);
no real IdP, so **no OIDC flow was exercised against a live IdP**. The
`mock-idp` + `fastify.inject` tests cover the auth code paths offline. Every
claim above is a procedure, not a verified deployment.