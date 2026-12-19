#!/bin/sh
# Executed as root inside the isolated dependency build only.
set -eu
test "$(dpkg --print-architecture)" = amd64
root=/tmp/atlas-apt
input=/run/atlas-bootstrap
mkdir -p "$root/empty" "$root/lists/partial" "$root/archives/partial" "$root/extract"
chmod 755 "$root" "$root/empty"
trap 'rm -rf "$root"' EXIT
version="$(cat "$input/version")"
sha="$(cat "$input/sha256")"
test "$(stat -c %s "$input/ca.deb")" -gt 0
test "$(stat -c %s "$input/ca.deb")" -le 1048576
printf '%s  %s\n' "$sha" "$input/ca.deb" | sha256sum -c -
test "$(dpkg-deb -f "$input/ca.deb" Package)" = ca-certificates
test "$(dpkg-deb -f "$input/ca.deb" Version)" = "$version"
test "$(dpkg-deb -f "$input/ca.deb" Architecture)" = all
dpkg-deb -x "$input/ca.deb" "$root/extract"
find "$root/extract/usr/share/ca-certificates/mozilla" -type f -name '*.crt' \
    -exec cat {} + > "$root/ca.pem"
test -s "$root/ca.pem"
grep -q '^-----BEGIN CERTIFICATE-----$' "$root/ca.pem"
chmod 644 "$root/ca.pem"
rm -rf "$root/extract"
base=https://snapshot.ubuntu.com/ubuntu/20261214T120000Z
# Snapshot:no prevents auto-rewriting of the already fixed URI.
cat > "$root/sources.sources" <<EOF
Types: deb
URIs: $base/
Suites: noble noble-updates noble-security noble-backports
Components: main universe
Architectures: amd64
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
Snapshot: no
EOF
# Explicit source/config/list/cache isolation. No stock archive or proxy fallback.
cat > "$root/apt.conf" <<EOF
Dir::Etc::parts "$root/empty";
Dir::Etc::main "/dev/null";
Dir::Etc::sourcelist "$root/sources.sources";
Dir::Etc::sourceparts "$root/empty";
Dir::Etc::preferences "/dev/null";
Dir::Etc::preferencesparts "$root/empty";
Dir::State::lists "$root/lists";
Dir::Cache::archives "$root/archives";
Dir::Cache::pkgcache "";
Dir::Cache::srcpkgcache "";
Acquire::Languages "none";
Acquire::Retries "0";
Acquire::http::Timeout "15";
Acquire::https::Timeout "15";
Acquire::http::AllowRedirect "false";
Acquire::https::AllowRedirect "false";
Acquire::http::Proxy "DIRECT";
Acquire::https::Proxy "DIRECT";
Acquire::https::Verify-Peer "true";
Acquire::https::Verify-Host "true";
Acquire::https::CaInfo "$root/ca.pem";
Acquire::Check-Date "true";
Acquire::Check-Valid-Until "true";
Acquire::AllowInsecureRepositories "false";
Acquire::AllowDowngradeToInsecureRepositories "false";
APT::Get::AllowUnauthenticated "false";
EOF
export APT_CONFIG="$root/apt.conf"
echo "stage=authenticated-ca-bootstrap version=$version sha256=$sha"
echo "stage=signed-snapshot-update"
apt-get update --error-on=any
echo "stage=all-source-policy"
apt-cache policy > "$root/policy"
cat "$root/policy"
# Every policy URL must be the exact fixed snapshot; reject file/live/mixed
# archive sources (dpkg status is not an archive).
awk -v base="$base" '
/^[[:space:]]*[0-9]+[[:space:]]/ {
    if ($2 == "/var/lib/dpkg/status") next
    if ($2 != base && $2 != base "/") bad=1
    else count++
}
END {exit (bad || count == 0)}' "$root/policy"
# Confirm the CA input is independently present in the container's signed index.
apt-cache show "ca-certificates=$version" > "$root/ca-policy"
awk -v hash="$sha" '
/^SHA256: / {n++; if ($2 != hash) bad=1}
END {exit (bad || n == 0)}' "$root/ca-policy"
set -- osmium-tool=1.16.0-1build1 python3=3.12.3-0ubuntu2.1 python3-venv=3.12.3-0ubuntu2.1 python3-requests=2.31.0+dfsg-1ubuntu1.2 "ca-certificates=$version"
echo "stage=snapshot-install-simulation"
apt-get install --simulate --no-install-recommends "$@" > "$root/simulation"
cat "$root/simulation"
apt-get --print-uris --yes --download-only install --no-install-recommends "$@" > "$root/uris"
cat "$root/uris"
# With an empty archive cache, each Inst must have a fixed-snapshot fetch.
# Fail closed on any malformed/non-approved URI or unaccounted download.
expected="$(awk '/^Inst / {n++} END {print n+0}' "$root/simulation")"
test "$expected" -gt 0
awk -v base="$base/pool/" -v expected="$expected" '
BEGIN {q=sprintf("%c",39)}
substr($0,1,1)==q {
    uri=$1; n++
    if (substr(uri,length(uri),1)!=q ||
        index(substr(uri,2,length(uri)-2),base)!=1 ||
        $3 !~ /^[0-9]+$/) bad=1
}
END {exit (bad || n != expected)}' "$root/uris"
echo "stage=snapshot-download"
apt-get --yes --download-only install --no-install-recommends "$@"
# Verify the actual CA deb against the runner's independently authenticated bytes.
set -- "$root/archives"/ca-certificates_*_all.deb
test "$#" = 1
test -f "$1"
printf '%s  %s\n' "$sha" "$1" | sha256sum -c -
echo "stage=snapshot-install-no-network"
apt-get --no-download --yes install --no-install-recommends \
    osmium-tool=1.16.0-1build1 python3=3.12.3-0ubuntu2.1 \
    python3-venv=3.12.3-0ubuntu2.1 python3-requests=2.31.0+dfsg-1ubuntu1.2 \
    "ca-certificates=$version"
test "$(dpkg-query -W -f='${Version}' ca-certificates)" = "$version"
test -s /etc/ssl/certs/ca-certificates.crt
rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*
python3 -m venv --system-site-packages /opt/atlas
