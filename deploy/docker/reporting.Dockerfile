# ASTRA reporting scaffold image (Phase 2 Tract 8).
# BUILD CONTEXT: services/reporting (standalone package).
#   docker build -f deploy/docker/reporting.Dockerfile services/reporting
# Base: python:3.13-slim (D2). Multi-stage; non-root runtime; no secrets
# baked in (D8). Build needs network (pip index; PyYAML installs from PyPI).
# Console script `reporting` read from [project.scripts] in pyproject.toml.
# The PDF writer is pure Python and the VOEvent export uses stdlib
# xml.etree (PHASE2_REPORTING_SCOPE D4/D5) - no system libraries needed.
FROM python:3.13-slim AS build
WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.13-slim
LABEL org.opencontainers.image.title="astra-reporting" \
      org.opencontainers.image.source="https://github.com/hirushadewminabandara/NASA-Anomaly-Detection"
WORKDIR /app
COPY --from=build /install /usr/local
COPY config.example.yaml ./config.example.yaml
RUN mkdir -p /app/out && chown nobody:nogroup /app/out
USER nobody
ENTRYPOINT ["reporting"]
CMD ["--help"]