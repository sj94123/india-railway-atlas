"""Single approved source pin; streaming transfer only, never stage or publish."""
import hashlib
import http.client
import json
import pathlib
import re
import sys

HOST = "download.geofabrik.de"
BASE = "/asia/india/"
NAME = "india-261215.osm.pbf"
SIZE = 1723878705
MD5 = "f3ccb8e6682aa976afc92f272b285ee3"
CHUNK = 1024 * 1024
CHECKSUM_CAP = 65536
PBF_TYPES = {"application/octet-stream", "application/x-protobuf", "application/vnd.openstreetmap.data+pbf"}
CHECKSUM_TYPES = {"text/plain", "application/octet-stream"}

def require(ok, message):
    if not ok:
        raise ValueError(message)

def headers(response, cap, types, exact=None):
    items = response.getheaders()
    def one(key, default=None):
        values = [v for k, v in items if k.lower() == key]
        require(len(values) <= 1, "duplicate " + key)
        return values[0] if values else default
    record = {"status": response.status, "contentLength": one("content-length"),
              "contentType": one("content-type"), "contentEncoding": one("content-encoding"),
              "transferEncoding": one("transfer-encoding"), "contentRange": one("content-range"),
              "lastModified": one("last-modified"), "etag": one("etag")}
    print("SOURCE_HTTP " + json.dumps(record, sort_keys=True), flush=True)
    require(response.status == 200, "expected HTTP 200; redirects and partial responses forbidden")
    require(record["contentRange"] is None and record["transferEncoding"] is None, "unexpected framing")
    require(record["contentEncoding"] in (None, "identity"), "unexpected encoding")
    require((record["contentType"] or "").split(";")[0].strip().lower() in types, "unexpected content type")
    length = record["contentLength"]
    require(length is not None and re.fullmatch(r"[0-9]+", length), "missing or invalid length")
    n = int(length)
    require(0 < n <= cap and (exact is None or n == exact), "unexpected content length")
    return n

def stream(response, out, length):
    digest = hashlib.md5()
    total = 0
    while True:
        block = response.read(min(CHUNK, length-total+1))
        if not block:
            break
        total += len(block)
        require(total <= length, "stream exceeds expected length")
        digest.update(block)
        out.write(block)
    require(total == length, "truncated stream")
    return digest.hexdigest()

def get(path, target, cap, types, exact=None):
    # No redirect handling, no automatic retry, verified TLS, no content decoding.
    connection = http.client.HTTPSConnection(HOST, timeout=60)
    try:
        print("SOURCE_URL https://" + HOST + path, flush=True)
        connection.request("GET", path, headers={"Accept-Encoding":"identity", "User-Agent":"IndiaRailwayAtlas-source-validation/1.0"})
        response = connection.getresponse()
        length = headers(response, cap, types, exact)
        with target.open("xb") as out:
            return stream(response, out, length)
    finally:
        connection.close()

def download(directory, fetch=get):
    raw = directory / NAME
    check = directory / "provider.md5"
    part = directory / (NAME + ".part")
    checkpart = directory / "provider.md5.part"
    paths = (raw, check, part, checkpart)
    require(not any(p.exists() or p.is_symlink() for p in paths), "fresh download paths required")
    try:
        fetch(BASE+NAME+".md5", checkpart, CHECKSUM_CAP, CHECKSUM_TYPES)
        value = re.fullmatch(r"([0-9a-fA-F]{32}) [ *]([^\r\n]+)\r?\n?", checkpart.read_text(encoding="ascii"))
        require(value and value[1].lower() == MD5 and value[2] == NAME, "pinned provider checksum mismatch")
        result = fetch(BASE+NAME, part, SIZE, PBF_TYPES, SIZE)
        require(result == MD5 and part.stat().st_size == SIZE, "actual source length or MD5 mismatch")
        part.rename(raw)
        checkpart.rename(check)
        print("PINNED_SOURCE_VERIFIED " + json.dumps({"filename":NAME,"bytes":SIZE,"md5":MD5}), flush=True)
    except BaseException:
        for p in paths:
            p.unlink(missing_ok=True)
        raise

if __name__ == "__main__":
    download(pathlib.Path(sys.argv[1]))
