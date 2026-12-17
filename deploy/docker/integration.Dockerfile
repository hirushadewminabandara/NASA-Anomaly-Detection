# ASTRA integration harness scaffold image (Phase 2 Tract 8; portability
# fix 2026-12-17: the sibling deps are now [tool.uv.sources] relative paths,
# so the image no longer recreates the old Windows-absolute /E:/... layout).
# BUILD CONTEXT: REPO ROOT.
#   docker build -f deploy/docker/integration.Dockerfile .
# The harness imports its four sibling services as path dependencies.
# services/integration/pyproject.toml declares them via [tool.uv.sources]
# relative paths (portable on any OS). `uv pip install` does not apply
# tool.uv.sources (that is a uv-project setting for uv sync/lock/run), so
# the five packages are installed together in one explicit command - the
# siblings satisfy the harness's plain-name deps from the co-install set.
# Base: python:3.13-slim (integration requires-python >=3.11,<3.14).
# Multi-stage; non-root runtime; no secrets baked in (D8). Build needs network.
# Entrypoint read from the service README (no console script declared):
#   python -m integration --config config.example.yaml
FROM python:3.13-slim AS build
WORKDIR /build

# Sibling path dependencies + the harness itself, in the relative layout
# the [tool.uv.sources] entries expect (../<sibling> next to integration).
COPY services/diffextract/pyproject.toml services/diffextract/README.md /build/services/diffextract/
COPY services/diffextract/src /build/services/diffextract/src
COPY services/anomaly/pyproject.toml services/anomaly/README.md /build/services/anomaly/
COPY services/anomaly/src /build/services/anomaly/src
COPY services/crossmatch/pyproject.toml services/crossmatch/README.md /build/services/crossmatch/
COPY services/crossmatch/src /build/services/crossmatch/src
COPY services/triage/pyproject.toml services/triage/README.md /build/services/triage/
COPY services/triage/src /build/services/triage/src
COPY services/integration/pyproject.toml services/integration/README.md /build/services/integration/
COPY services/integration/src /build/services/integration/src

# uv pinned to the version verified locally (uv 0.12.7); one install command
# for all five packages so the plain-name sibling deps resolve in-image.
RUN pip install --no-cache-dir uv==0.12.7 \
 && uv pip install --prefix=/install \
      /build/services/diffextract \
      /build/services/anomaly \
      /build/services/crossmatch \
      /build/services/triage \
      /build/services/integration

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