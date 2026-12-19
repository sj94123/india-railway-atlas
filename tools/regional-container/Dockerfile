# Dependency recipe for review; NOT a workflow or authorization to build.
# Requires externally enforced acquisition/build time, storage and log ceilings.
FROM --platform=linux/amd64 ubuntu@sha256:2cdbdced2e493da98397988c0b9d4da21e8d4e4294a9bda51ee17d2df95e246a
ARG DEBIAN_FRONTEND=noninteractive
# Fixed archive snapshot, signed Release and package hashes checked by apt.
# No live archive fallback; no --allow-unauthenticated or disabled signature checks.
RUN set -eu; \
    echo "stage=architecture-and-configured-archives"; \
    dpkg --print-architecture; test "$(dpkg --print-architecture)" = amd64; \
    cat /etc/apt/sources.list.d/ubuntu.sources; \
    grep -Eq '^Components:.*[[:space:]]main([[:space:]]|$)' /etc/apt/sources.list.d/ubuntu.sources; \
    grep -Eq '^Components:.*[[:space:]]universe([[:space:]]|$)' /etc/apt/sources.list.d/ubuntu.sources; \
    snapshot=20261214T120000Z; \
    echo "stage=signed-snapshot-update snapshot=$snapshot"; \
    apt-get -o Acquire::Retries=0 -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 update --error-on=any --snapshot "$snapshot"; \
    echo "stage=signed-snapshot-package-policy"; \
    apt policy --snapshot "$snapshot" osmium-tool python3 python3-venv python3-requests ca-certificates > /tmp/atlas-apt-policy; \
    cat /tmp/atlas-apt-policy; \
    grep -F "https://snapshot.ubuntu.com/ubuntu/$snapshot" /tmp/atlas-apt-policy; \
    if grep -E 'https?://' /tmp/atlas-apt-policy | grep -vF "https://snapshot.ubuntu.com/ubuntu/$snapshot"; then echo "Unexpected non-snapshot archive"; exit 1; fi; \
    set -- osmium-tool=1.16.0-1build1 python3=3.12.3-0ubuntu2.1 python3-venv=3.12.3-0ubuntu2.1 python3-requests=2.31.0+dfsg-1ubuntu1.2 ca-certificates; \
    echo "stage=snapshot-install-simulation"; \
    apt-get -o Acquire::Retries=0 -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 install --simulate --no-install-recommends --snapshot "$snapshot" "$@"; \
    echo "stage=snapshot-install"; \
    apt-get -o Acquire::Retries=0 -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 install -y --no-install-recommends --snapshot "$snapshot" "$@"; \
    rm -f /tmp/atlas-apt-policy; \
    rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*; \
    python3 -m venv --system-site-packages /opt/atlas
COPY regional-wheel.lock /tmp/regional-wheel.lock
RUN /opt/atlas/bin/python -m pip --isolated install --index-url https://pypi.org/simple --no-cache-dir --disable-pip-version-check --timeout 15 --retries 0 --no-deps --only-binary=:all: --require-hashes -r /tmp/regional-wheel.lock && \
    /opt/atlas/bin/python -m pip check && \
    /opt/atlas/bin/python -c "import osmium, requests, importlib.metadata as m; assert m.version('osmium') == '4.4.0'; assert requests.__version__ == '2.31.0'" && \
    rm /tmp/regional-wheel.lock
ENV PATH=/opt/atlas/bin:$PATH PYTHONDONTWRITEBYTECODE=1 HOME=/scratch
USER 65532:65532
WORKDIR /scratch
