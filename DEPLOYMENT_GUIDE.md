# ASTRA Deployment Guide

> **Read this first — honest status.** The deployment layer (`deploy/`) is
> scaffold-grade: every Dockerfile, the compose file, and the Kubernetes
> manifests were validated by construction + YAML parse, but **none of them has
> ever been executed** (no Docker daemon or cluster existed while they were
> written). You will be the first to run them, so expect first-run debugging.
> Nothing here is a verified production deployment, and no step below turns
> ASTRA into an autonomous planet *discovery* system — it flags candidates;
> humans and telescopes confirm them.

## 1. What you are actually deploying

ASTRA has two separable halves:

| Half | What it is | State |
|---|---|---|
| **Web review platform** | Next.js frontend + Fastify BFF (auth, RBAC, candidate list/review UI) | Runs, but serves **mock/fixture candidate data**. Live persistence wiring is a deferred phase. |
| **Detection pipeline** | Python services (ingest, crossmatch, triage, anomaly, diffextract, **exoplanet**, …) | The **exoplanet transit track runs on real MAST/TESS data** (validated end-to-end). The rest are scaffold/libraries. |

So "deploy ASTRA" means: stand up the web platform (containerized), and run
detection as batch jobs. It is not a turnkey, real-time planet-hunting service.

## 2. Pick your path

- **Local / demo (recommended first):** Docker Compose. Fastest, no cluster.
- **Production:** Kubernetes. Full procedure in `PRODUCTION_DEPLOYMENT_RUNBOOK.md`.

## 3. Local deployment (Docker Compose)

### Prerequisites
- Docker Engine + Docker Compose v2.
- No OIDC IdP needed for the default dev mode.

### Bring it up
```bash
cd deploy
docker compose up --build                 # BFF :4000 + frontend :3000
```
With the dev OIDC provider (mock login):
```bash
docker compose --profile oidc up --build  # adds mock-idp :4100
```

### Verify it is up
| Check | URL |
|---|---|
| Frontend | http://localhost:3000 |
| BFF health | http://localhost:4000/health |
| mock-idp discovery (oidc profile) | http://localhost:4100/.well-known/openid-configuration |

### What you will see
The review UI listing **mock candidates**. Auth depends on `AUTH_MODE`:
- `dev` (default): no real login; roles are simulated.
- `oidc`: real Authorization-Code + PKCE flow against the mock-idp (or a real IdP).

Ports are host-mappable via `BFF_PORT` / `FRONTEND_PORT` / `MOCK_IDP_PORT`.
Every env value is a `${VAR:-default}` placeholder; put real values in an
**uncommitted** `.env` (never commit secrets).

### Likely first-run hiccups (expected, not misuse on your part)
- The compose build context is the repo root, so the first build copies a lot
  (including `node_modules` / `.venv`); a root `.dockerignore` is a known
  deferred gap. Builds are slow the first time.
- These images have never been built before; if a build fails, it is a
  first-run issue to debug, not something you did wrong.

## 4. Production deployment (summary)

Follow `PRODUCTION_DEPLOYMENT_RUNBOOK.md` for the full procedure. In short:

1. **Build & push images** (repo-root context) for each service + the two web images.
2. **`kubectl apply -k deploy/k8s/`** (namespace, configmap, secrets, web workloads, integration job).
3. **Real OIDC IdP** (Keycloak/Auth0): register a confidential client, redirect
   URI `https://<host>/api/v1/auth/callback`, scopes `openid profile email`,
   roles claim mapped to `operator/reviewer/pi_admin/read_only`. Set
   `AUTH_MODE=oidc` and `SESSION_COOKIE_SECURE=true`.
4. **Required before scaling:** the BFF session store is **in-memory (single
   replica)**. For multiple replicas add a shared session store (e.g. Redis) or
   run one replica with sticky sessions.
5. **Postgres:** persistence is SQLite; production should migrate to Postgres
   (outline in runbook §5).

Replace the `astra/<name>:local` placeholder images with your registry tags or
pods will ImagePullBackOff.

## 5. Running real planet detection (the part that touches real data)

The exoplanet transit track is the piece that works on real telescope data.
Validated end-to-end this session on **TIC 261136679** (TESS Sector 1, 2-min
cadence, 18,279 points): fetch the light curve from MAST, parse the FITS,
preprocess, run BLS.

Honest operating notes:
- This is a **batch/CLI analysis**, not a live web service. You run it per
  target (or batch over many targets).
- It **flags candidates**; a flag is not a discovery. Shallow / short-period
  signals are exactly where false positives live (stellar variability,
  systematics, background eclipsing binaries). Full vetting (odd/even depth,
  secondary eclipse, centroid motion, contamination) + follow-up observations
  are required before anything is called a planet.
- A couple of catalog adapters (SIMBAD, MPC) are currently blocked upstream, so
  crossmatch coverage is partial.

Suggested next step: wrap the validated fetch → preprocess → BLS flow into a
small shipped CLI in `services/exoplanet` so it is a one-command run per target.

## 6. Hard boundaries (read before "going live")

- Web UI serves **mock data**; live persistence wiring is deferred.
- **In-memory sessions** → single-replica only until a shared store lands.
- **SQLite** persistence; Postgres migration is future work.
- `mock-idp` is **dev only** — never in production.
- No secret exists in the repo; all are placeholders.
- **No software confirms a discovery.** Confirmation needs telescope time,
  independent validation, and (for naming) the IAU / registry process.

## 7. Quick reference

- **Ports:** frontend 3000 · BFF 4000 · mock-idp 4100.
- **Health:** BFF `GET /health` (unauthenticated) · frontend `GET /`.
- **Key env:** `AUTH_MODE` (dev|oidc), `OIDC_ISSUER`, `OIDC_CLIENT_ID`,
  `OIDC_CLIENT_SECRET*** `OIDC_REDIRECT_URI`, `OIDC_SCOPES`, `OIDC_ROLE_CLAIM`,
  `SESSION_COOKIE_SECURE`, `BFF_PORT`, `FRONTEND_PORT`.
- **Docs:** `deploy/README.md` (scaffold detail) ·
  `PRODUCTION_DEPLOYMENT_RUNBOOK.md` (production) ·
  `PHASE2_DEPLOYMENT_SCOPE.md` (decision record).