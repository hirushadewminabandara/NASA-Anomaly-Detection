# ASTRA diffextract scaffold image (Phase 2 Tract 8).
# BUILD CONTEXT: services/diffextract (standalone package).
#   docker build -f deploy/docker/diffextract.Dockerfile services/diffextract
# Base: python:3.13-slim (D2: diffextract requires-python >=3.11,<3.14 - 3.13
# satisfies the cap). Multi-stage; non-root runtime; no secrets baked in (D8).
# Build needs network (pip index; the image-differencing deps install from PyPI).
# Console script `diffextract` read from [project.scripts] in pyproject.toml.
FROM python:3.13-slim AS build
WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN pip install --no-cache-dir --prefix=/install .

FROM python:3.13-slim
LABEL org.opencontainers.image.title="astra-diffextract" \
      org.opencontainers.image.source="https://github.com/hirushadewminabandara/NASA-Anomaly-Detection"
WORKDIR /app
COPY --from=build /install /usr/local
COPY config.example.yaml ./config.example.yaml
RUN mkdir -p /app/out && chown nobody:nogroup /app/out
USER nobody
ENTRYPOINT ["diffextract"]
CMD ["--help"]