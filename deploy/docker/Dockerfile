# syntax=docker/dockerfile:1.7

# ------------------------------------------------------------------------------
# Stage 1: Compile the Blood to WebAssembly
# Runs natively on $BUILDPLATFORM: the output is the same for every platform.
# ------------------------------------------------------------------------------
FROM --platform=$BUILDPLATFORM docker.io/library/debian:trixie-slim AS build

ARG BLOOD_VERSION=0.0.22

RUN apt-get update \
    && apt-get install -y --no-install-recommends ca-certificates clang curl git lld \
    && rm -rf /var/lib/apt/lists/*

RUN curl -fsSL --retry 5 --retry-delay 3 --retry-all-errors "https://raw.githubusercontent.com/anomalyco/blood/v${BLOOD_VERSION}/tools/install/install.sh" -o /tmp/install.sh \
    && sh /tmp/install.sh --version "${BLOOD_VERSION}" \
    && rm /tmp/install.sh

WORKDIR /app

COPY workspace.blood package.lock ./
COPY game ./game
COPY sim ./sim
COPY models ./models
COPY metal ./metal
COPY tools/build.sh ./tools/build.sh

RUN mkdir web && ~/.blood/bin/blood pkg fetch && tools/build.sh

# ------------------------------------------------------------------------------
# Stage 2: Serve the files (nginx, not root, port 8080)
# ------------------------------------------------------------------------------
FROM docker.io/nginxinc/nginx-unprivileged:1.30-alpine-slim AS runtime

LABEL org.opencontainers.image.title="Stockton" \
      org.opencontainers.image.description="A death metal ride from the Buller Gorge to the mine, in Blood." \
      org.opencontainers.image.source="https://github.com/jpgnz/blood-stockton"

COPY deploy/docker/nginx.conf /etc/nginx/conf.d/default.conf
# The terrain and the song get their own layer, so releases that don't change them are small to pull.
COPY web/data /usr/share/nginx/html/data
COPY web/*.* /usr/share/nginx/html/
COPY --from=build --chmod=644 /app/web/game.wasm /app/web/metal.wasm /usr/share/nginx/html/

ARG APP_VERSION=dev
ENV APP_VERSION=${APP_VERSION}

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
    CMD wget -q --spider http://127.0.0.1:8080/up || exit 1
