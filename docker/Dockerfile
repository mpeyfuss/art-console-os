# The Linux that builds the system image, for a Mac with Docker (docker/build.sh).
FROM debian:trixie
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential bc bison flex cpio rsync unzip wget curl file perl python3 \
      git ca-certificates patch diffutils findutils gawk libncurses-dev libssl-dev \
      pkg-config xz-utils bzip2 gzip zstd lz4 which procps debianutils device-tree-compiler \
      swig python3-dev python3-setuptools libgnutls28-dev uuid-dev e2fsprogs mtools \
    && rm -rf /var/lib/apt/lists/*
# Buildroot refuses some packages as root
RUN useradd -m -u 1000 build && mkdir /work && chown build /work
USER build
RUN git config --global --add safe.directory '*'
WORKDIR /work
