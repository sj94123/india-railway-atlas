"""Regional metadata-only gate; never downloads a PBF or authorizes bulk work."""
import http.client
import json
import re
import sys

HOST = "download.geofabrik.de"
NAME = "central-zone-261215.osm.pbf"
PATH = "/asia/india/central-zone/" + NAME
PBF_CAP = 400 * 1024 * 1024
MD5_CAP = 1024

def size(response, cap):
    if response.status != 200:
        raise ValueError("http_status")
    headers = response.getheaders()
    def values(key):
        return [v for k, v in headers if k.lower() == key]
    enc = values("content-encoding")
    if len(enc) > 1 or (enc and enc[0].strip().lower() != "identity"):
        raise ValueError("encoding")
    if values("transfer-encoding") or values("content-range"):
        raise ValueError("framing")
    lengths = values("content-length")
    if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,10}", lengths[0]):
        raise ValueError("length")
    n = int(lengths[0])
    if not 0 < n <= cap:
        raise ValueError("cap")
    return n

def request(method, path, cap, factory):
    # Only these two method/path/cap tuples are possible; no redirect handler,
    # proxy discovery, credentials, fallback or retry. Do not read HEAD body.
    if (method, path, cap) not in (("HEAD", PATH, PBF_CAP),
                                   ("GET", PATH + ".md5", MD5_CAP)):
        raise ValueError("request_scope")
    connection = factory(HOST, timeout=12)
    try:
        connection.request(method, path, headers={
            "Accept-Encoding": "identity", "Connection": "close",
            "User-Agent": "IndiaRailwayAtlas-regional-metadata/1.0"})
        response = connection.getresponse()
        try:
            n = size(response, cap)
            if method == "HEAD":
                return n
            data = response.read(n)
            if len(data) != n or response.read(1):
                raise ValueError("checksum_length")
            return data
        finally:
            response.close()
    finally:
        connection.close()

def collect(factory=None):
    factory = factory or http.client.HTTPSConnection
    n = request("HEAD", PATH, PBF_CAP, factory)
    raw = request("GET", PATH + ".md5", MD5_CAP, factory)
    match = re.fullmatch(rb"([0-9a-fA-F]{32}) [ *]" +
                         re.escape(NAME.encode()) + rb"\r?\n?", raw)
    if not match:
        raise ValueError("named_checksum")
    return {
        "schema": "regional-source-metadata-90-v1",
        "source": "https://" + HOST + PATH,
        "checksum": "https://" + HOST + PATH + ".md5",
        "methods": ["HEAD PBF", "GET named MD5"],
        "pbfBodyBytesRead": 0,
        "expectedBytesProvisional": n,
        "providerMd5Provisional": match.group(1).decode("ascii").lower(),
        "status": "metadata-only-pending-independent-review",
        "bulkAuthorized": False,
    }

def main():
    try:
        evidence = json.dumps(collect(), sort_keys=True, separators=(",", ":"))
        if len(evidence.encode("ascii")) > 2048:
            raise ValueError("output_cap")
        print("REGIONAL_METADATA_90 " + evidence, flush=True)
        return 0
    except Exception:
        # Do not log remote headers, bodies, tracebacks or contributor data.
        print("REGIONAL_METADATA_90 unknown; metadata validation failed; bulk disabled",
              flush=True)
        return 1

if __name__ == "__main__":
    sys.exit(main())
