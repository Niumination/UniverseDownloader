"""Probing HTTP ringan sebelum unduhan penuh (FR-04).

HEAD lalu fallback GET `Range: bytes=0-0`. Mendeteksi panjang, tipe,
nama file, dukungan `Range`, `ETag`, `Last-Modified`, redirect.
"""
from __future__ import annotations

import http.client
import re
import socket
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

from .naming import filename_from_headers
from .source import SourceKind, classify

__all__ = ["ProbeResult", "probe", "DEFAULT_UA"]

DEFAULT_UA = "UniverseDownloader/0.1 (+local; no telemetry)"
_REDIRECTS = {301, 302, 303, 307, 308}
_RANGE_TOTAL = re.compile(r"/(\d+)\s*$")


@dataclass
class ProbeResult:
    url: str                         # URL akhir setelah redirect
    original_url: str
    kind: SourceKind
    status: int | None = None
    content_type: str | None = None
    content_length: int | None = None   # ukuran total (bukan panjang respons kecil)
    content_disposition: str | None = None
    accept_ranges: bool = False
    etag: str | None = None
    last_modified: str | None = None
    filename: str | None = None
    redirects: list = field(default_factory=list)
    supports_range: bool = False
    headers: dict = field(default_factory=dict)
    error: str | None = None

    @property
    def downloadable_direct(self) -> bool:
        return self.kind in (SourceKind.DIRECT_FILE, SourceKind.UNKNOWN)


def _request(method: str, url: str, headers: dict, timeout: float) -> http.client.HTTPResponse:
    parts = urlsplit(url)
    conn_cls = http.client.HTTPSConnection if parts.scheme == "https" else http.client.HTTPConnection
    host = parts.hostname or ""
    port = parts.port
    conn = conn_cls(host, port, timeout=timeout)
    path = parts.path or "/"
    if parts.query:
        path += "?" + parts.query
    conn.request(method, path, headers=headers)
    return conn.getresponse(), conn


def _norm_headers(resp: http.client.HTTPResponse) -> dict:
    return {k.lower(): v for k, v in resp.getheaders()}


def probe(
    url: str,
    *,
    headers: dict | None = None,
    timeout: float = 20.0,
    max_redirects: int = 10,
) -> ProbeResult:
    """Probe URL; kembalikan info + klasifikasi. Tidak melempar pada error jaringan
    (dikembalikan di `.error`) kecuali skema tidak valid."""
    base_headers = {"User-Agent": DEFAULT_UA, "Accept": "*/*"}
    if headers:
        base_headers.update(headers)

    current = url
    redirects: list = []
    result = ProbeResult(url=current, original_url=url, kind=SourceKind.UNKNOWN)

    try:
        # 1) HEAD dengan follow redirect manual
        hdrs = _try_request("HEAD", current, base_headers, timeout, max_redirects, redirects)
        final_url, resp_headers, status = hdrs
        result.redirects = redirects
        if status is not None and status not in _REDIRECTS and status < 400:
            _fill(result, current=final_url, resp_headers=resp_headers, status=status)
            # 2) Jika panjang/range tak jelas, GET range probe
            if result.content_length is None or not result.accept_ranges:
                _range_probe(result, base_headers, timeout)
            return result

        # HEAD gagal/diolak -> GET range probe
        result.redirects = redirects
        _range_probe(result, base_headers, timeout, url=current)
        return result
    except (http.client.HTTPException, OSError, socket.timeout, ValueError) as exc:
        result.error = f"{type(exc).__name__}: {exc}"
        result.kind = classify(current)
        result.url = current
        return result


def _try_request(method, url, headers, timeout, max_redirects, redirects):
    current = url
    for _ in range(max_redirects + 1):
        resp, conn = _request(method, current, headers, timeout)
        try:
            hdrs = _norm_headers(resp)
            status = resp.status
            # baca & buang body untuk membebaskan koneksi
            try:
                resp.read(1)
            except Exception:
                pass
            if status in _REDIRECTS and "location" in hdrs:
                loc = hdrs["location"]
                new_url = urljoin(current, loc)
                redirects.append({"from": current, "to": new_url, "status": status})
                current = new_url
                continue
            return current, hdrs, status
        finally:
            resp.close()
            conn.close()
    return current, {}, None


def _fill(result: ProbeResult, *, current, resp_headers, status) -> None:
    result.url = current
    result.status = status
    result.headers = resp_headers
    result.content_type = resp_headers.get("content-type")
    result.content_disposition = resp_headers.get("content-disposition")
    result.etag = resp_headers.get("etag")
    result.last_modified = resp_headers.get("last-modified")
    ar = resp_headers.get("accept-ranges", "").lower()
    result.accept_ranges = "bytes" in ar
    cl = resp_headers.get("content-length")
    if cl and cl.isdigit():
        result.content_length = int(cl)
    result.filename = filename_from_headers(resp_headers, current, "download")
    result.kind = classify(
        current,
        content_type=result.content_type,
        content_disposition=result.content_disposition,
        accept_ranges=result.accept_ranges,
    )
    result.supports_range = result.accept_ranges and (result.content_length is not None)


def _range_probe(result: ProbeResult, headers: dict, timeout: float, url: str | None = None) -> None:
    target = url or result.url
    h = dict(headers)
    h["Range"] = "bytes=0-0"
    try:
        resp, conn = _request("GET", target, h, timeout)
    except (http.client.HTTPException, OSError, socket.timeout):
        return
    try:
        hdrs = _norm_headers(resp)
        status = resp.status
        # redirect pada GET range
        if status in _REDIRECTS and "location" in hdrs:
            return
        # baca 1 byte
        try:
            resp.read(1)
        except Exception:
            pass
        result.status = status
        result.headers.update(hdrs)
        result.content_type = result.content_type or hdrs.get("content-type")
        result.content_disposition = result.content_disposition or hdrs.get("content-disposition")
        result.etag = result.etag or hdrs.get("etag")
        result.last_modified = result.last_modified or hdrs.get("last-modified")
        result.url = target
        if not result.filename:
            result.filename = filename_from_headers(hdrs, target, "download")

        if status == 206:
            result.accept_ranges = True
            cr = hdrs.get("content-range", "")
            m = _RANGE_TOTAL.search(cr)
            if m:
                result.content_length = int(m.group(1))
        elif status == 200:
            # server mengabaikan Range -> tidak support range; ambil total dari content-length
            cl = hdrs.get("content-length")
            if cl and cl.isdigit() and result.content_length is None:
                result.content_length = int(cl)
            result.accept_ranges = result.accept_ranges or "bytes" in hdrs.get("accept-ranges", "").lower()
        result.supports_range = result.accept_ranges and (result.content_length is not None)
        result.kind = classify(
            target,
            content_type=result.content_type,
            content_disposition=result.content_disposition,
            accept_ranges=result.accept_ranges,
        )
    finally:
        resp.close()
        conn.close()
