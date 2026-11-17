"""Minimal HTTP transport.

Fetchers take the transport as a constructor argument, so tests can pass a
function that returns canned bytes and never touch the network.
"""

from __future__ import annotations

import urllib.error
import urllib.request
from collections.abc import Callable

HttpGet = Callable[[str], bytes]

_USER_AGENT = "Mozilla/5.0 (compatible; uranium-tracker/0.1)"


class FetchError(RuntimeError):
    """A live data source could not be reached or returned something unusable."""


def urllib_get(url: str, timeout: float = 30.0) -> bytes:
    """GET a URL with the standard library and return the response body."""
    if not url.startswith("https://"):
        raise FetchError(f"Refusing to fetch non-HTTPS URL: {url}")
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise FetchError(f"HTTP {exc.code} from {url}") from exc
    except (urllib.error.URLError, TimeoutError) as exc:
        raise FetchError(f"Could not reach {url}: {exc}") from exc
