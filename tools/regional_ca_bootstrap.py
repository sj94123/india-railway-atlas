"""Capability-only CA acquisition; no host APT mutation or provider data.

Trust root: ubuntu-keyring installed by the Ubuntu 24.04 hosted runner image;
verify its package-owned files and record version/keyring SHA256. Host TLS uses
the runner's normal trust store, never copied into the container. Fetch only
signed InRelease, its SHA256-bound main/amd64 index, and the selected CA deb.
"""
import datetime as dt
import hashlib
import lzma
import os
from pathlib import Path
import re
import ssl
import subprocess
import sys
import time
import urllib.request
from email.utils import parsedate_to_datetime

BASE = "https://snapshot.ubuntu.com/ubuntu/20261214T120000Z/"
SNAPSHOT = dt.datetime(2026, 12, 14, 12, tzinfo=dt.timezone.utc)
SUITES = ("noble", "noble-updates", "noble-security")
INDEX = "main/binary-amd64/Packages.xz"
KEYRING = Path("/usr/share/keyrings/ubuntu-archive-keyring.gpg")
MIB = 1024 * 1024
MAX_RELEASE = 2 * MIB
MAX_INDEX = 8 * MIB
MAX_EXPANDED = 48 * MIB
MAX_CA = MIB
MAX_TOTAL = 32 * MIB
SHA = re.compile(r"[0-9a-f]{64}")
VERSION = re.compile(r"[A-Za-z0-9.+:~\-]{1,100}")
DEB = re.compile(r"pool/main/c/ca-certificates/ca-certificates_[A-Za-z0-9.+:~\-]+_all\.deb")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("snapshot_redirect_refused")


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify(data, size, sha):
    require(SHA.fullmatch(sha) and len(data) == size and digest(data) == sha,
            "signed_size_or_sha256_mismatch")
    return data


class Fetcher:
    def __init__(self, deadline):
        self.deadline = deadline
        self.total = 0
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), NoRedirect(),
            urllib.request.HTTPSHandler(context=ssl.create_default_context()))

    def remaining(self):
        seconds = self.deadline - time.monotonic()
        require(seconds > 0, "bootstrap_deadline")
        return seconds

    def get(self, relative, cap):
        require(re.fullmatch(r"dists/noble(?:-updates|-security)?/(?:InRelease|main/binary-amd64/Packages\.xz)", relative)
                or DEB.fullmatch(relative), "non_snapshot_path")
        require(0 < cap <= MAX_INDEX, "invalid_fetch_cap")
        url = BASE + relative
        with self.opener.open(url, timeout=min(15, self.remaining())) as response:
            require(response.geturl() == url and response.status == 200,
                    "non_snapshot_response")
            require(response.headers.get("Content-Encoding", "identity") == "identity",
                    "unexpected_content_encoding")
            advertised = response.headers.get("Content-Length")
            if advertised is not None:
                require(0 <= int(advertised) <= cap, "oversized_response")
            data = bytearray()
            while True:
                self.remaining()
                chunk = response.read(min(65536, cap + 1 - len(data),
                                          MAX_TOTAL + 1 - self.total))
                if not chunk:
                    break
                data.extend(chunk)
                self.total += len(chunk)
                require(len(data) <= cap and self.total <= MAX_TOTAL,
                        "bootstrap_byte_limit")
            require(len(data) > 0, "empty_response")
            return bytes(data)


def fields(paragraph):
    result = {}
    key = None
    for line in paragraph.splitlines():
        if line.startswith((" ", "\t")):
            require(key is not None, "invalid_continuation")
            result[key] += "\n" + line
        else:
            key, sep, value = line.partition(":")
            require(sep and key not in result, "duplicate_or_invalid_field")
            result[key] = value.strip()
    return result


def index_record(release, suite, now):
    record = fields(release.decode("utf-8"))
    require(record.get("Origin") == "Ubuntu" and record.get("Suite") == suite
            and record.get("Codename") == "noble", "signed_release_origin")
    date = parsedate_to_datetime(record["Date"])
    require(date.tzinfo and date <= SNAPSHOT and date <= now, "signed_release_date")
    if "Valid-Until" in record:
        expiry = parsedate_to_datetime(record["Valid-Until"])
        require(expiry.tzinfo and expiry >= now and expiry >= date,
                "signed_release_expired")
    rows = [line.split() for line in record["SHA256"].splitlines() if line.strip()]
    matches = [row for row in rows if len(row) == 3 and row[2] == INDEX]
    require(len(matches) == 1, "missing_or_ambiguous_signed_index")
    sha, size, _ = matches[0]
    require(SHA.fullmatch(sha) and 0 < int(size) <= MAX_INDEX, "signed_index_limit")
    return int(size), sha


def decode_index(compressed):
    """Decode authenticated XZ streams under the original cumulative limits."""
    require(0 < len(compressed) <= MAX_INDEX, "xz_compressed_limit")
    magic = b"\xfd7zXZ\x00"
    data = bytearray()
    pos = streams = padding = 0
    while pos < len(compressed):
        start = pos
        tail = compressed[pos:pos + len(magic)]
        if tail != magic:
            if magic.startswith(tail):
                raise ValueError("xz_truncated_header")
            raise ValueError("xz_trailing_junk" if streams else "xz_invalid_header")
        decoder = lzma.LZMADecompressor(format=lzma.FORMAT_XZ, memlimit=64 * MIB)
        expanded_before = len(data)
        while not decoder.eof:
            if decoder.needs_input:
                require(pos < len(compressed), "xz_truncated_stream")
                end = min(pos + 65536, len(compressed))
                chunk = compressed[pos:end]
                pos = end
            else:
                chunk = b""
            try:
                data.extend(decoder.decompress(chunk, max_length=min(65536, MAX_EXPANDED + 1 - len(data))))
            except lzma.LZMAError as exc:
                reason = "xz_memory_limit" if "memory usage limit" in str(exc).lower() else "xz_invalid_stream"
                raise ValueError(f"{reason} stream={streams + 1} expanded={len(data)}") from exc
            require(len(data) <= MAX_EXPANDED, "xz_expanded_limit")
        unused = len(decoder.unused_data)
        pos -= unused
        require(pos > start and (pos - start) % 4 == 0, "xz_invalid_consumption")
        require(decoder.check != lzma.CHECK_NONE and lzma.is_check_supported(decoder.check),
                "xz_missing_or_unsupported_integrity_check")
        streams += 1
        # XZ stream padding is zero bytes, a multiple of four, after a stream only.
        pad = re.compile(rb"\x00*").match(compressed, pos).end() - pos
        require(pad % 4 == 0, "xz_invalid_padding")
        pos += pad
        padding += pad
        # Bound log volume even for an index containing many tiny streams.
        if streams <= 16:
            print(f"xz stream={streams} eof={decoder.eof} unused={unused} "
                  f"expanded={len(data) - expanded_before} padding={pad}", flush=True)
    require(streams > 0 and pos == len(compressed), "xz_incomplete_consumption")
    print(f"xz complete streams={streams} padding={padding} expanded={len(data)} "
          f"memlimit={64 * MIB}", flush=True)
    return data


def candidates(compressed):
    data = decode_index(compressed)
    result = []
    for paragraph in data.decode("utf-8").split("\n\n"):
        if not paragraph.strip():
            continue
        if not re.search(r"(?m)^Package: ca-certificates$", paragraph):
            continue
        row = fields(paragraph.strip())
        require(row.get("Package") == "ca-certificates" and row.get("Architecture") == "all"
                and VERSION.fullmatch(row["Version"]) and DEB.fullmatch(row["Filename"])
                and SHA.fullmatch(row["SHA256"]) and 0 < int(row["Size"]) <= MAX_CA,
                "invalid_or_oversized_ca_record")
        result.append((row["Version"], row["Filename"], int(row["Size"]), row["SHA256"]))
    return result


def command(args, timeout=15):
    return subprocess.run(args, check=True, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, timeout=timeout).stdout


def choose(rows):
    require(rows, "missing_ca_package")
    best = rows[0]
    for row in rows[1:]:
        if row[0] == best[0]:
            require(row == best, "conflicting_same_version_ca")
        elif subprocess.run(["dpkg", "--compare-versions", row[0], "gt", best[0]],
                            timeout=5, check=False).returncode == 0:
            best = row
    return best


def bootstrap(context, work, deadline):
    require(os.path.isfile(KEYRING), "missing_runner_archive_keyring")
    version = command(["dpkg-query", "-W", "-f=${Status} ${Version}", "ubuntu-keyring"]).decode()
    require(version.startswith("install ok installed "), "untrusted_runner_keyring")
    require(not command(["dpkg", "-V", "ubuntu-keyring"]).strip(), "runner_keyring_modified")
    print("runner ubuntu-keyring:", version, "sha256:", digest(KEYRING.read_bytes()), flush=True)
    fetch = Fetcher(deadline)
    rows = []
    now = dt.datetime.now(dt.timezone.utc)
    for suite in SUITES:
        signed = fetch.get("dists/" + suite + "/InRelease", MAX_RELEASE)
        source, release = work / (suite + ".InRelease"), work / (suite + ".Release")
        source.write_bytes(signed)
        # gpgv must succeed before any Release field is trusted.
        command(["gpgv", "--keyring", str(KEYRING), "--output", str(release), str(source)],
                timeout=min(15, fetch.remaining()))
        size, sha = index_record(release.read_bytes(), suite, now)
        index = verify(fetch.get("dists/" + suite + "/" + INDEX, size), size, sha)
        print("signed index:", suite, "sha256:", sha, "bytes:", size, flush=True)
        if suite == "noble":
            previous = "2a6a199e1031a5c279cb346646d594993f35b1c03dd4a82aaa0323980dd92451"
            print("signed noble index matches #98:", sha == previous, flush=True)
            require(sha == previous, "signed_noble_index_changed_since_98")
        rows.extend(candidates(index))
    version, filename, size, sha = choose(rows)
    data = verify(fetch.get(filename, size), size, sha)
    fetch.remaining()
    # No context input until all signatures, hashes and size checks pass.
    output = context / "bootstrap"
    output.mkdir(mode=0o755)
    deb = output / "ca.deb"
    deb.write_bytes(data)
    require(command(["dpkg-deb", "-f", str(deb), "Package"]).decode().strip()
            == "ca-certificates", "unexpected_deb_package")
    require(command(["dpkg-deb", "-f", str(deb), "Version"]).decode().strip()
            == version, "unexpected_deb_version")
    require(command(["dpkg-deb", "-f", str(deb), "Architecture"]).decode().strip()
            == "all", "unexpected_deb_architecture")
    (output / "sha256").write_text(sha + "\n")
    (output / "version").write_text(version + "\n")
    for path in output.iterdir():
        path.chmod(0o644)
    print("verified CA:", version, "sha256:", sha, "bytes:", size,
          "total download:", fetch.total, flush=True)


if __name__ == "__main__":
    context, work = map(Path, sys.argv[1:3])
    bootstrap(context, work, float(sys.argv[3]))
