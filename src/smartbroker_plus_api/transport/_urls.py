"""URL helpers for building absolute API endpoint URLs."""

from urllib.parse import urlparse


def absolute_url(base_url: str, path: str) -> str:
    """Build an absolute URL from a base URL and an absolute path.

    Extracts only ``scheme://host[:port]`` from *base_url* and
    concatenates the given *path* so that relative path prefixes
    configured in the httpx client do not interfere.

    Args:
        base_url: Any URL; only scheme, host, and port are used.
        path: Absolute path starting with ``/``.

    Returns:
        A fully-qualified URL string.
    """
    parsed = urlparse(base_url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    return f"{origin}{path}"
