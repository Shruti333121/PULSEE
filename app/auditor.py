"""
Fetching + parsing logic for Page Pulse, kept separate from the FastAPI
routing layer so it can be unit tested without spinning up the app.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

REQUEST_TIMEOUT_SECONDS = 10.0
USER_AGENT = "PagePulse/1.0 (+https://digitalheroesco.com)"


class AuditError(Exception):
    """Raised whenever a URL can't be turned into a report.

    Carries an HTTP status code so the API layer can translate it
    directly into a FastAPI HTTPException without re-deciding the code.
    """

    def __init__(self, status_code: int, message: str):
        self.status_code = status_code
        self.message = message
        super().__init__(message)


def _validate_url(url: str) -> str:
    """Normalize and sanity-check the URL before we try to fetch it."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise AuditError(400, "URL must start with http:// or https://")
    if not parsed.netloc:
        raise AuditError(400, "URL is missing a domain, e.g. https://example.com")
    return url


def _extract_report_fields(html: str) -> dict:
    """Pull the on-page signals out of raw HTML. Pure function, no I/O."""
    soup = BeautifulSoup(html, "html.parser")

    title_tag = soup.title
    title = title_tag.get_text(strip=True) if title_tag and title_tag.string else None

    meta_tag = soup.find("meta", attrs={"name": "description"})
    meta_description = meta_tag.get("content", "").strip() if meta_tag else None
    if meta_description == "":
        meta_description = None

    h1_count = len(soup.find_all("h1"))

    images = soup.find_all("img")
    total_images = len(images)
    images_missing_alt = sum(
        1 for img in images if not img.get("alt", "").strip()
    )

    # Word count reflects body content only -- title/meta text lives in
    # <head> and isn't "page copy" a reader would actually see and read.
    # Also strip <script>/<style> so their text doesn't inflate the count.
    body = soup.body or soup
    for tag in body(["script", "style", "noscript"]):
        tag.decompose()
    visible_text = body.get_text(separator=" ")
    word_count = len(visible_text.split())

    return {
        "title": title,
        "meta_description": meta_description,
        "h1_count": h1_count,
        "total_images": total_images,
        "images_missing_alt": images_missing_alt,
        "word_count": word_count,
    }


async def audit_url(url: str) -> dict:
    """Fetch `url` and return a full audit report as a dict.

    Raises AuditError (never a raw exception) for every failure mode,
    so the API layer only ever has to handle one exception type.
    """
    url = _validate_url(url)

    start = time.perf_counter()
    try:
        async with httpx.AsyncClient(
            follow_redirects=True,
            timeout=REQUEST_TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT},
        ) as client:
            response = await client.get(url)
    except httpx.TimeoutException:
        raise AuditError(504, f"Timed out waiting for {url} to respond")
    except httpx.ConnectError:
        raise AuditError(502, f"Could not connect to {url} (check the domain/DNS)")
    except httpx.RequestError as exc:
        raise AuditError(502, f"Request to {url} failed: {exc}")

    elapsed_ms = (time.perf_counter() - start) * 1000

    content_type = response.headers.get("content-type", "")
    if "text/html" not in content_type.lower():
        raise AuditError(
            422,
            f"Expected an HTML page but got content-type '{content_type or 'unknown'}'",
        )

    fields = _extract_report_fields(response.text)

    return {
        "url": url,
        "status_code": response.status_code,
        "response_time_ms": round(elapsed_ms, 1),
        **fields,
    }
