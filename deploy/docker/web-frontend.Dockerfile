# ASTRA web frontend scaffold image (Phase 2 Tract 8).
# BUILD CONTEXT: REPO ROOT (see web-bff.Dockerfile header).
#   docker build -f deploy/docker/web-frontend.Dockerfile .
# Node 20 LTS (no engines field exists - recorded gap, scope note D2).
# Multi-stage: npm ci -> `next build` (frontend package.json `build` script,
# read from source) -> runtime `next start -p 3000` (`start` script).
# Non-root runtime (node image `node` user); no secrets baked in (D8).
# Build needs network (npm registry). Note: the build was NOT executed here
# (no daemon - scope note §5); if `next build` requires env vars the scaffold
# does not know about, that surfaces at first real build (documented risk).
FROM node:20-alpine AS build
WORKDIR /repo
COPY services/web/package.json services/web/package-lock.json ./
COPY services/web/bff/package.json bff/
COPY services/web/frontend/package.json frontend/
COPY services/web/e2e/package.json e2e/
RUN npm ci
COPY services/web/frontend frontend
RUN npm run build -w frontend

FROM node:20-alpine
LABEL org.opencontainers.image.title="astra-web-frontend" \
      org.opencontainers.image.source="https://github.com/hirushadewminabandara/NASA-Anomaly-Detection"
WORKDIR /repo
ENV NODE_ENV=production
COPY --from=build /repo/package.json package.json
COPY --from=build /repo/node_modules node_modules
COPY --from=build /repo/frontend frontend
USER node
EXPOSE 3000
WORKDIR /repo/frontend
# start script = next start -p 3000 (frontend package.json, read from source).
CMD ["npm", "run", "start"]