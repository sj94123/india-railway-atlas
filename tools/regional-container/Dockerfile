# Dependency recipe for review; NOT a workflow or authorization to build.
# Requires externally enforced acquisition/build time, storage and log ceilings.
FROM --platform=linux/amd64 ubuntu@sha256:2cdbdced2e493da98397988c0b9d4da21e8d4e4294a9bda51ee17d2df95e246a
ARG DEBIAN_FRONTEND=noninteractive
# BuildKit read-only mounts keep the authenticated bootstrap input out of layers.
# The capability workflow prepares an exact, ephemeral context first.
RUN --mount=type=bind,source=bootstrap,target=/run/atlas-bootstrap,readonly \
    --mount=type=bind,source=install-snapshot.sh,target=/run/install-snapshot.sh,readonly \
    /bin/sh /run/install-snapshot.sh
COPY regional-wheel.lock /tmp/regional-wheel.lock
RUN /opt/atlas/bin/python -m pip --isolated install --index-url https://pypi.org/simple --no-cache-dir --disable-pip-version-check --timeout 15 --retries 0 --no-deps --only-binary=:all: --require-hashes -r /tmp/regional-wheel.lock && \
    /opt/atlas/bin/python -m pip check && \
    /opt/atlas/bin/python -c "import osmium, requests, importlib.metadata as m; assert m.version('osmium') == '4.4.0'; assert requests.__version__ == '2.31.0'" && \
    rm /tmp/regional-wheel.lock
ENV PATH=/opt/atlas/bin:$PATH PYTHONDONTWRITEBYTECODE=1 HOME=/scratch
USER 65532:65532
WORKDIR /scratch
