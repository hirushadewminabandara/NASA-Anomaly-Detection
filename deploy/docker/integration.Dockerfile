# ASTRA integration harness scaffold image (Phase 2 Tract 8).
# BUILD CONTEXT: REPO ROOT - the read-only integration pyproject pins
# Windows-absolute file:// path dependencies on siblings:
#   astra-diffextract @ file:///E:/AI%20PROJECT/NASA/services/diffextract
#   (plus anomaly, crossmatch, triage - see services/integration/pyproject.toml)
# Build from the repo root:
#   docker build -f deploy/docker/integration.Dockerfile .
# The image recreates that literal path under /E:/AI PROJECT/NASA/services/
# so pip resolves the deps WITHOUT modifying the read-only pyproject (F3).
# Destinations contain spaces -> JSON-array COPY form (unambiguous for every
# builder; dockerfile-utils flags the plain quoted form).
# Production builds need a monorepo-aware dependency strategy (published
# wheels or a build kit) - recorded gap, PHASE2_DEPLOYMENT_SCOPE D3/D4.
# Base: python:3.13-slim (integration requires-python >=3.11,<3.14).
# Multi-stage; non-root runtime; no secrets baked in (D8). Build needs network.
# Entrypoint read from the service README (no console script declared):
#   python -m integration --config config.example.yaml
FROM python:3.13-slim AS build
WORKDIR /build

# Sibling path-dependency targets at their literal pinned locations.
COPY ["services/diffextract/pyproject.toml", "/E:/AI PROJECT/NASA/services/diffextract/pyproject.toml"]
COPY ["services/diffextract/README.md", "/E:/AI PROJECT/NASA/services/diffextract/README.md"]
COPY ["services/diffextract/src", "/E:/AI PROJECT/NASA/services/diffextract/src"]
COPY ["services/anomaly/pyproject.toml", "/E:/AI PROJECT/NASA/services/anomaly/pyproject.toml"]
COPY ["services/anomaly/README.md", "/E:/AI PROJECT/NASA/services/anomaly/README.md"]
COPY ["services/anomaly/src", "/E:/AI PROJECT/NASA/services/anomaly/src"]
COPY ["services/crossmatch/pyproject.toml", "/E:/AI PROJECT/NASA/services/crossmatch/pyproject.toml"]
COPY ["services/crossmatch/README.md", "/E:/AI PROJECT/NASA/services/crossmatch/README.md"]
COPY ["services/crossmatch/src", "/E:/AI PROJECT/NASA/services/crossmatch/src"]
COPY ["services/triage/pyproject.toml", "/E:/AI PROJECT/NASA/services/triage/pyproject.toml"]
COPY ["services/triage/README.md", "/E:/AI PROJECT/NASA/services/triage/README.md"]
COPY ["services/triage/src", "/E:/AI PROJECT/NASA/services/triage/src"]

# The harness itself.
COPY ["services/integration/pyproject.toml", "/E:/AI PROJECT/NASA/services/integration/pyproject.toml"]
COPY ["services/integration/README.md", "/E:/AI PROJECT/NASA/services/integration/README.md"]
COPY ["services/integration/src", "/E:/AI PROJECT/NASA/services/integration/src"]

RUN pip install --no-cache-dir --prefix=/install "/E:/AI PROJECT/NASA/services/integration"

FROM python:3.13-slim
LABEL org.opencontainers.image.title="astra-integration" \
      org.opencontainers.image.source="https://github.com/hirushadewminabandara/NASA-Anomaly-Detection"
WORKDIR /app
COPY --from=build /install /usr/local
COPY services/integration/config.example.yaml ./config.example.yaml
RUN mkdir -p /app/out && chown nobody:nogroup /app/out
USER nobody
ENTRYPOINT ["python", "-m", "integration"]
CMD ["--help"]