# Dependency recipe for review; NOT a workflow or authorization to build.
# Requires externally enforced acquisition/build time, storage and log ceilings.
FROM --platform=linux/amd64 ubuntu@sha256:2cdbdced2e493da98397988c0b9d4da21e8d4e4294a9bda51ee17d2df95e246a
ARG DEBIAN_FRONTEND=noninteractive
# Fixed archive snapshot, signed Release and package hashes checked by apt.
# No live archive fallback; no --allow-unauthenticated or disabled signature checks.
RUN test "$(dpkg --print-architecture)" = amd64 && \
    apt-get -o Acquire::Retries=0 -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 update --snapshot 20261214T120000Z && \
    apt-get -o Acquire::Retries=0 -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15 install -y --no-install-recommends --snapshot 20261214T120000Z \
    osmium-tool=1.16.0-1build1 python3=3.12.3-0ubuntu2.1 python3-venv=3.12.3-0ubuntu2.1 python3-requests=2.31.0+dfsg-1ubuntu1.2 ca-certificates && \
    rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/* && \
    python3 -m venv --system-site-packages /opt/atlas
COPY regional-wheel.lock /tmp/regional-wheel.lock
RUN /opt/atlas/bin/python -m pip --isolated install --index-url https://pypi.org/simple --no-cache-dir --disable-pip-version-check --timeout 15 --retries 0 --no-deps --only-binary=:all: --require-hashes -r /tmp/regional-wheel.lock && \
    /opt/atlas/bin/python -m pip check && \
    /opt/atlas/bin/python -c "import osmium, requests, importlib.metadata as m; assert m.version('osmium') == '4.4.0'; assert requests.__version__ == '2.31.0'" && \
    rm /tmp/regional-wheel.lock
ENV PATH=/opt/atlas/bin:$PATH PYTHONDONTWRITEBYTECODE=1 HOME=/scratch
USER 65532:65532
WORKDIR /scratch
