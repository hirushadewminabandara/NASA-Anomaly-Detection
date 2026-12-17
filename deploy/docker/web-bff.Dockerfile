# ASTRA web BFF scaffold image (Phase 2 Tract 8).
# BUILD CONTEXT: REPO ROOT (npm workspaces root is services/web; the compose
# file uses context `..` and resolves this dockerfile relative to itself).
#   docker build -f deploy/docker/web-bff.Dockerfile .
# Node 20 LTS: NO engines field exists in any services/web package.json
# (recorded gap, scope note D2) - node:20-alpine is the documented choice.
# The BFF has NO build step (start = tsx src/server.ts, read from
# services/web/bff/package.json) - deps install + source copy only.
# Multi-stage; non-root runtime (node image `node` user); no secrets baked in
# (D8) - OIDC_*/AUTH_MODE env is injected at runtime (compose/k8s).
# Build needs network (npm registry).
FROM node:20-alpine AS build
WORKDIR /repo
COPY services/web/package.json services/web/package-lock.json ./
COPY services/web/bff/package.json bff/
COPY services/web/frontend/package.json frontend/
COPY services/web/e2e/package.json e2e/
RUN npm ci
COPY services/web/bff bff

FROM node:20-alpine
LABEL org.opencontainers.image.title="astra-web-bff" \
      org.opencontainers.image.source="https://github.com/hirushadewminabandara/NASA-Anomaly-Detection"
WORKDIR /repo
ENV NODE_ENV=production
COPY --from=build /repo/package.json package.json
COPY --from=build /repo/node_modules node_modules
COPY --from=build /repo/bff bff
USER node
# BFF_PORT env key + default 4000 read from services/web/bff/src/config.ts
# (intEnv("BFF_PORT", 4000)); BFF_HOST likewise.
EXPOSE 4000
WORKDIR /repo/bff
# start script = tsx src/server.ts (no compile step in the BFF package).
CMD ["npm", "run", "start"]