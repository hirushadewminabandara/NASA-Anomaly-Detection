# ASTRA ingest (RAPID replay adapter) scaffold image (Phase 2 Tract 8).
# BUILD CONTEXT: services/ingest/rapid_replay_adapter (standalone package).
#   docker build -f deploy/docker/ingest.Dockerfile services/ingest/rapid_replay_adapter
# Base: python:3.13-slim (D2: requires-python >=3.11; 3.13 also satisfies the
# <3.14 caps of diffextract/integration). Multi-stage; non-root runtime; no
# secrets baked in (D8). Build needs network (pip index).
# Entrypoint read from the service README (no console script declared):
#   python -m rapid_replay_adapter --config config.example.yaml --replay-dir ...
FROM python:3.13-slim AS build
WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.13-slim
LABEL org.opencontainers.image.title="astra-rapid-replay-adapter" \
      org.opencontainers.image.source="https://github.com/hirushadewminabandara/NASA-Anomaly-Detection"
WORKDIR /app
COPY --from=build /install /usr/local
COPY config.example.yaml ./config.example.yaml
RUN mkdir -p /app/out && chown nobody:nogroup /app/out
USER nobody
ENTRYPOINT ["python", "-m", "rapid_replay_adapter"]
CMD ["--help"]