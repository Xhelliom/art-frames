"""Bounded public HTTPS requests with DNS pinning; never fetch NAS/private services."""

from __future__ import annotations

import http.client
import ipaddress
import json
import socket
import ssl
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urljoin, urlsplit

USER_AGENT = "ArtFrames/0.1 (self-hosted art display)"
# The Art Institute of Chicago asks for this header, and its image server refuses requests without it.
_AIC = {"AIC-User-Agent": "ArtFrames/0.1 (self-hosted art display; https://github.com/brianmuse/art-frames)"}
HOST_HEADERS = {"api.artic.edu": _AIC, "www.artic.edu": _AIC}


class FetchError(ValueError):
    def __init__(self, message, *, status=None):
        super().__init__(message)
        self.status = status


def public_address(host: str, port: int) -> str:
    addresses = sorted({item[4][0] for item in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})
    # IPv4 first: a server without IPv6 would fail on an address that sorts ahead of it.
    addresses.sort(key=lambda addr: ":" in addr)
    if not addresses or any(not ipaddress.ip_address(addr).is_global for addr in addresses):
        raise FetchError("The source must resolve exclusively to public internet addresses")
    return addresses[0]


class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, address: str, port: int):
        super().__init__(host, port, timeout=15, context=ssl.create_default_context())
        self.address = address

    def connect(self):
        # Use the checked address for the socket, and the original hostname for SNI
        # and certificate verification. A second DNS lookup would allow rebinding.
        raw = socket.create_connection((self.address, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


@contextmanager
def _get(url: str, hosts: set[str] | None, extra: dict, redirects: int = 3):
    """The response to a GET, after every redirect has passed the address checks."""
    for _ in range(redirects + 1):
        parts = urlsplit(url)
        if (
            parts.scheme != "https"
            or not parts.hostname
            or parts.username
            or parts.password
            or parts.port not in (None, 443)
        ):
            raise FetchError("Only public HTTPS URLs on port 443 are supported")
        host = parts.hostname.lower()
        if hosts is not None and host not in hosts:
            raise FetchError("The image host is not approved for this museum")
        address = public_address(host, 443)
        conn = PinnedHTTPS(host, address, 443)
        try:
            target = parts.path or "/"
            if parts.query:
                target += "?" + parts.query
            headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity", **HOST_HEADERS.get(host, {}), **extra}
            conn.request("GET", target, headers=headers)
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location:
                    raise FetchError("Source returned an invalid redirect")
                url = urljoin(url, location)
                continue  # every redirected address is validated and pinned again
            if response.status != 200 and not ("Range" in extra and response.status == 206):
                raise FetchError(f"Source returned HTTP {response.status}", status=response.status)
            yield response
            return
        finally:
            conn.close()
    raise FetchError("Source returned too many redirects")


def _length(response, limit):
    """The announced size, or None. Refuses a size over the limit."""
    length = response.getheader("Content-Length")
    if length and int(length) > limit:
        raise FetchError("Source exceeds the download size limit")
    return int(length) if length else None


def fetch(url: str, *, hosts: set[str] | None = None, limit: int = 25_000_000, first: int | None = None,
          headers: dict | None = None, redirects: int = 3) -> bytes:
    """The whole resource, or only its `first` bytes (a Range request; extra bytes are never read).
    `headers` go to every approved host the request reaches, so pass a credential only with `hosts` set."""
    extra = {**(headers or {}), **({} if first is None else {"Range": f"bytes=0-{first - 1}"})}
    with _get(url, hosts, extra, redirects) as response:
        if first is not None:
            return response.read(first)  # a server that ignores Range sends 200 and the whole file
        _length(response, limit)
        data = response.read(limit + 1)
        if len(data) > limit:
            raise FetchError("Source exceeds the download size limit")
        return data


def download(url: str, path: Path, *, hosts: set[str], limit: int, resumes: int = 0):
    """Write a large resource to a file, piece by piece. Refuses a file that arrives incomplete.

    A transfer cut short is continued from where it stopped, up to ``resumes`` times, as long as the server
    says it is still the same file (its ETag)."""
    size, length, etag = 0, None, None
    with open(path, "wb") as stream:
        while True:
            error = None
            try:
                extra = {"Range": f"bytes={size}-", "If-Range": etag} if size else {}
                with _get(url, hosts, extra) as response:
                    if size and response.status == 206:
                        if not (response.getheader("Content-Range") or "").startswith(f"bytes {size}-"):
                            raise FetchError("Source sent another part of the file")
                    else:  # the whole file: the first time, or because it changed
                        size, length, etag = 0, _length(response, limit), response.getheader("ETag")
                        stream.seek(0)
                        stream.truncate()
                    while piece := response.read(1_000_000):
                        size += len(piece)
                        if size > limit:
                            raise FetchError("Source exceeds the download size limit")
                        stream.write(piece)
            except (OSError, http.client.HTTPException) as cut:
                error = cut
            if error is None and (length is None or size == length):
                return
            if not resumes or not size or length is None or not etag or etag.startswith("W/"):
                raise error or FetchError("Source sent an incomplete file")
            resumes -= 1


def get_json(url: str, *, hosts: set[str], headers: dict | None = None) -> dict:
    return json.loads(fetch(url, hosts=hosts, limit=4_000_000, headers=headers))
