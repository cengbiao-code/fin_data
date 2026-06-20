"""#21 — Download policy and HTTP download utility for URL adapters.

Defines a ``DownloadPolicy`` that controls which URLs may be fetched
and how downloads are performed (retry, timeout, temp-directory), and
a ``download_pdf()`` helper that returns a local file path.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import requests

# ─────────────────────────────────────────────────────────────────────
#  Default allow-list  (HKEX + common IR domains)
# ─────────────────────────────────────────────────────────────────────

_DEFAULT_ALLOWED_DOMAINS = [
    "www1.hkexnews.hk",
    "www.hkexnews.hk",
    "www3.hkexnews.hk",
    "www5.hkexnews.hk",
    "hkexnews.hk",
    "doc.irasia.com",
    "www.doc.irasia.com",
]

_DEFAULT_TEMP_DIR = Path("/tmp") / "fin_report_downloads"


# ─────────────────────────────────────────────────────────────────────
#  DownloadPolicy
# ─────────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class DownloadPolicy:
    """Controls download behaviour for filing PDFs."""

    allowed_domains: list[str] = field(default_factory=lambda: list(_DEFAULT_ALLOWED_DOMAINS))
    temp_dir: Path = _DEFAULT_TEMP_DIR
    max_retries: int = 3
    retry_delay_seconds: float = 2.0
    download_timeout_seconds: float = 30.0
    max_file_size_mb: int = 100

    def validate_url(self, url: str) -> str:
        """Check *url* is from an allowed domain.  Returns the url on success."""
        parsed = urlparse(url)
        host = parsed.hostname or ""
        for allowed in self.allowed_domains:
            if host == allowed or host.endswith("." + allowed):
                return url
        allowed_fmt = ", ".join(self.allowed_domains)
        raise ValueError(
            f"Domain '{host}' is not in the allowed list: {allowed_fmt}"
        )

    def download(self, url: str) -> Path:
        """Download *url* to ``self.temp_dir`` and return the local path.

        Retries on HTTP 5xx and connection errors using exponential
        back-off.  Raises ``requests.RequestException`` when all retries
        are exhausted.
        """
        self.validate_url(url)
        self.temp_dir.mkdir(parents=True, exist_ok=True)

        last_exc: Exception | None = None
        for attempt in range(1, self.max_retries + 1):
            try:
                resp = requests.get(
                    url,
                    timeout=self.download_timeout_seconds,
                    stream=True,
                )
                resp.raise_for_status()

                content_length = resp.headers.get("content-length")
                if content_length and int(content_length) > self.max_file_size_mb * 1024 * 1024:
                    raise ValueError(
                        f"File too large: {content_length} bytes "
                        f"(limit {self.max_file_size_mb} MB)"
                    )

                local_name = f"{_safe_filename(url)}_{uuid.uuid4().hex[:8]}.pdf"
                local_path = self.temp_dir / local_name
                sha256 = hashlib.sha256()

                with local_path.open("wb") as f:
                    for chunk in resp.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
                            sha256.update(chunk)

                return local_path

            except requests.RequestException as exc:
                last_exc = exc
                if attempt < self.max_retries:
                    delay = self.retry_delay_seconds * (2 ** (attempt - 1))
                    time.sleep(delay)
                continue

        raise last_exc or RuntimeError(f"Download failed for {url}")   # type: ignore[misc]


# ─────────────────────────────────────────────────────────────────────
#  Internal helpers
# ─────────────────────────────────────────────────────────────────────


def _safe_filename(url: str) -> str:
    """Derive a short safe prefix from a URL for use in temp filenames."""
    parsed = urlparse(url)
    path = parsed.path.strip("/").replace("/", "_")
    # Take last 2 segments and strip non-alnum chars
    safe = "".join(c for c in path if c.isalnum() or c in ("_", "-"))[-60:]
    if not safe:
        safe = "download"
    return safe
