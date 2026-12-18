"""Two independent metadata-only requests; no PBF GET or bulk authorization."""
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

from regional_metadata_90 import (
    HOST, NAME, PATH, PBF_CAP, MD5_CAP, DiagnosticFailure, classify, size,
)

BASE = "https://" + HOST
PREFIX = "REGIONAL_METADATA_94"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if fp is not None:
            fp.close()
        raise DiagnosticFailure("http_status", status=code)


def proxy_policy(proxies):
    # Use only the runner's HTTPS proxy setting, if present. An unauthenticated
    # HTTP CONNECT proxy is permitted; urllib honors the runner NO_PROXY list.
    # No proxy credentials, arbitrary schemes/paths, discovery or fallback.
    value = proxies.get("https")
    if not value:
        return {}
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "http" or not parsed.hostname or
            parsed.username is not None or parsed.password is not None or
            parsed.path not in ("", "/") or parsed.query or parsed.fragment or
            any(c.isspace() for c in value)):
        raise ValueError("request_scope")
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise ValueError("request_scope")
    return {"https": value}


def make_opener():
    return urllib.request.build_opener(
        urllib.request.ProxyHandler(proxy_policy(urllib.request.getproxies())),
        NoRedirect(),
    )


def request(method, path, cap, opener):
    if (method, path, cap) not in (("GET", PATH + ".md5", MD5_CAP),
                                   ("HEAD", PATH, PBF_CAP)):
        raise ValueError("request_scope")
    url = BASE + path
    req = urllib.request.Request(url, method=method, headers={
        "Accept-Encoding": "identity", "Connection": "close",
        "User-Agent": "IndiaRailwayAtlas-regional-metadata/1.0",
    })
    try:
        response = opener.open(req, timeout=12)
    except urllib.error.HTTPError as exc:
        exc.close()
        raise DiagnosticFailure("http_status", status=exc.code) from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, Exception):
            raise exc.reason from None
        raise OSError("network") from None
    try:
        if response.geturl() != url:
            raise ValueError("request_scope")
        n = size(response, cap)
        if method == "HEAD":
            return n
        data = response.read(n)
        if len(data) != n or response.read(1):
            raise ValueError("checksum_length")
        return data
    finally:
        response.close()


def checksum(raw):
    match = re.fullmatch(rb"([0-9a-fA-F]{32}) [ *]" +
                         re.escape(NAME.encode()) + rb"\r?\n?", raw)
    if not match:
        raise DiagnosticFailure("named_checksum", "checksum_parse")
    return match.group(1).decode("ascii").lower()


def failure(exc, stage):
    item = classify(exc, stage)
    report = {"ok": False, "stage": item.stage, "reason": item.reason}
    if item.status is not None:
        report["httpStatus"] = item.status
    return report


def collect(opener=None):
    # A construction failure does not create requests. Otherwise each exact
    # endpoint is attempted once, even if the other fails. No partial pin.
    if opener is None:
        opener = make_opener()
    report = {"schema": "regional-source-metadata-94-v1",
              "source": BASE + PATH, "checksum": BASE + PATH + ".md5",
              "pbfBodyBytesRead": 0, "bulkAuthorized": False,
              "status": "metadata-only-incomplete"}
    try:
        raw = request("GET", PATH + ".md5", MD5_CAP, opener)
        try:
            digest = checksum(raw)
            report["checksumOutcome"] = {"ok": True, "providerMd5Provisional": digest}
        except Exception as exc:
            report["checksumOutcome"] = failure(exc, "checksum_parse")
    except Exception as exc:
        report["checksumOutcome"] = failure(exc, "checksum_get")
    try:
        n = request("HEAD", PATH, PBF_CAP, opener)
        report["headOutcome"] = {"ok": True, "expectedBytesProvisional": n}
    except Exception as exc:
        report["headOutcome"] = failure(exc, "pbf_head")
    if report["checksumOutcome"]["ok"] and report["headOutcome"]["ok"]:
        report["status"] = "metadata-only-pending-independent-review"
    return report


def main():
    print(PREFIX + " entry; bulk disabled", flush=True)
    try:
        report = collect()
        evidence = json.dumps(report, sort_keys=True, separators=(",", ":"))
        if len(evidence.encode("ascii")) > 2048:
            raise DiagnosticFailure("output_cap", "output")
        print(PREFIX + " " + evidence, flush=True)
        return int(report["status"] != "metadata-only-pending-independent-review")
    except Exception as exc:
        result = failure(exc, "entry")
        result["bulkAuthorized"] = False
        print(PREFIX + " failure " + json.dumps(result, sort_keys=True), flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
