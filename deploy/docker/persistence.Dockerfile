# ASTRA persistence scaffold image (Phase 2 Tract 8).
# BUILD CONTEXT: services/persistence (standalone package).
#   docker build -f deploy/docker/persistence.Dockerfile services/persistence
# Base: python:3.13-slim (D2). Multi-stage; non-root runtime; no secrets
# baked in (D8). Build needs network (pip index). Console script `persistence`
# read from [project.scripts] in pyproject.toml. The SQLite store
# (database.path: persistence.sqlite3, relative to the config file) lands in
# /app; mount the astra-persistence-data volume (or a k8s PVC) at runtime for
# a durable store - the image itself holds no data.
FROM python:3.13-slim AS build
WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.13-slim
LABEL org.opencontainers.image.title="astra-persistence" \
      org.opencontainers.image.source="https://github.com/hirushadewminabandara/NASA-Anomaly-Detection"
WORKDIR /app
COPY --from=build /install /usr/local
COPY config.example.yaml ./config.example.yaml
COPY migrations ./migrations
RUN mkdir -p /app/out && chown -R nobody:nogroup /app/out /app/migrations
USER nobody
ENTRYPOINT ["persistence"]
CMD ["--help"]