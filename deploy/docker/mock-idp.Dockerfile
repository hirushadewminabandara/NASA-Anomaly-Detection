# ASTRA mock OIDC IdP scaffold image (Phase 2 Tract 8) - DEV ONLY (D4).
# BUILD CONTEXT: REPO ROOT.
#   docker build -f deploy/docker/mock-idp.Dockerfile .
# Source: services/web/e2e/mock-idp/server.mjs - node: built-ins only
# (node:http, node:crypto; read from source), so no npm install is needed.
# Port: MOCK_IDP_PORT ?? 4100 (server.mjs); client id MOCK_IDP_CLIENT_ID ??
# "astra-bff". Production needs a real IdP (§5.1) - this mock is for local
# dev OIDC flows only. Non-root runtime; no secrets baked in (D8).
FROM node:20-alpine
LABEL org.opencontainers.image.title="astra-mock-idp" \
      org.opencontainers.image.source="https://github.com/hirushadewminabandara/NASA-Anomaly-Detection"
WORKDIR /app
COPY services/web/e2e/mock-idp mock-idp
USER node
EXPOSE 4100
CMD ["node", "mock-idp/server.mjs"]