"""The only place that downloads anything. https europa.eu addresses only, size capped, offline aware."""
from __future__ import annotations

from urllib.parse import urljoin, urlsplit

import httpx

MAX_BYTES = 40 * 1024 * 1024
USER_AGENT = "CASI/1.0 (proposal evaluation tool)"


class SourceError(Exception):
    """code: offline | not_allowed | unreachable | http_error | too_large"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def official(url: str) -> bool:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return False
    return parts.scheme == "https" and (host == "europa.eu" or host.endswith(".europa.eu"))


class Fetcher:
    def __init__(self, offline: bool = False, transport: httpx.BaseTransport | None = None):
        self.offline = offline
        self.transport = transport

    def client(self) -> httpx.Client:
        return httpx.Client(timeout=60, transport=self.transport, headers={"User-Agent": USER_AGENT})

    def get(self, url: str) -> tuple[bytes, str]:
        """(content, final_url). Every redirect hop is checked against the allow rule."""
        if self.offline:
            raise SourceError("offline", f"Offline mode (CASI_OFFLINE=1): not fetching {url}")
        try:
            with self.client() as client:
                for _ in range(6):
                    if not official(url):
                        raise SourceError("not_allowed", f"Only https europa.eu addresses are fetched: {url}")
                    with client.stream("GET", url) as response:
                        if response.is_redirect:
                            url = urljoin(url, response.headers.get("location", ""))
                            continue
                        if response.status_code != 200:
                            raise SourceError("http_error", f"HTTP {response.status_code} for {url}")
                        body = bytearray()
                        for chunk in response.iter_bytes():
                            body += chunk
                            if len(body) > MAX_BYTES:
                                raise SourceError("too_large", f"File is larger than {MAX_BYTES} bytes: {url}")
                        return bytes(body), url
                raise SourceError("http_error", f"Too many redirects: {url}")
        except httpx.HTTPError as exc:
            raise SourceError("unreachable", f"Cannot reach {url} ({type(exc).__name__})") from exc
