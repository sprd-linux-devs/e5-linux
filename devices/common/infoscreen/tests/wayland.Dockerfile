FROM debian:trixie
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc libc6-dev pkg-config python3 libwayland-dev libwayland-bin cage \
    && rm -rf /var/lib/apt/lists/*
