# ASTRA anomaly scaffold image (Phase 2 Tract 8).
# BUILD CONTEXT: services/anomaly (standalone package).
#   docker build -f deploy/docker/anomaly.Dockerfile services/anomaly
# Base: python:3.13-slim (D2). Multi-stage; non-root runtime; no secrets
# baked in (D8). Build needs network (pip index). Console script `anomaly`
# read from [project.scripts] in pyproject.toml.
FROM python:3.13-slim AS build
WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.13-slim
LABEL org.opencontainers.image.title="astra-anomaly" \
      org.opencontainers.image.source="https://github.com/hirushadewminabandara/NASA-Anomaly-Detection"
WORKDIR /app
COPY --from=build /install /usr/local
COPY config.example.yaml ./config.example.yaml
RUN mkdir -p /app/out && chown nobody:nogroup /app/out
USER nobody
ENTRYPOINT ["anomaly"]
CMD ["--help"]