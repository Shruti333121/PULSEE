"""
Tests for app.auditor.

Covers:
  - the happy path (parsing a well-formed HTML page)
  - three failure cases: bad URL scheme, timeout, non-HTML content-type

_extract_report_fields is pure (no I/O) so it's tested directly with
sample HTML. audit_url is tested with respx mocking the network so
these tests don't depend on the internet being reachable.
"""
import httpx
import pytest
import respx

from app.auditor import AuditError, _extract_report_fields, audit_url

SAMPLE_HTML = """
<html>
<head>
  <title>  Welcome to Acme  </title>
  <meta name="description" content="Acme sells the finest widgets." />
</head>
<body>
  <h1>Acme Widgets</h1>
  <p>We make widgets that make your life easier and better every single day.</p>
  <img src="hero.jpg" alt="A widget in action" />
  <img src="logo.png" />
  <img src="banner.png" alt="" />
  <script>console.log("this should not be counted as words");</script>
</body>
</html>
"""


# ---------- happy path ----------

def test_extract_report_fields_happy_path():
    fields = _extract_report_fields(SAMPLE_HTML)

    assert fields["title"] == "Welcome to Acme"
    assert fields["meta_description"] == "Acme sells the finest widgets."
    assert fields["h1_count"] == 1
    assert fields["total_images"] == 3
    # logo.png has no alt attribute, banner.png has an empty alt -> both count
    assert fields["images_missing_alt"] == 2
    # word count should reflect only visible text, not the <script> contents
    assert fields["word_count"] == len(
        "Acme Widgets We make widgets that make your life easier and better every single day.".split()
    )


def test_extract_report_fields_missing_title_and_meta():
    html = "<html><body><p>Just a paragraph, nothing else.</p></body></html>"
    fields = _extract_report_fields(html)

    assert fields["title"] is None
    assert fields["meta_description"] is None
    assert fields["h1_count"] == 0
    assert fields["total_images"] == 0
    assert fields["images_missing_alt"] == 0


# ---------- failure case 1: malformed / unsupported URL ----------

@pytest.mark.asyncio
async def test_audit_url_rejects_non_http_scheme():
    with pytest.raises(AuditError) as exc_info:
        await audit_url("ftp://example.com/file")
    assert exc_info.value.status_code == 400


@pytest.mark.asyncio
async def test_audit_url_rejects_missing_domain():
    with pytest.raises(AuditError) as exc_info:
        await audit_url("https://")
    assert exc_info.value.status_code == 400


# ---------- failure case 2: timeout ----------

@pytest.mark.asyncio
@respx.mock
async def test_audit_url_translates_timeout():
    respx.get("https://slow-site.example").mock(
        side_effect=httpx.TimeoutException("timed out")
    )

    with pytest.raises(AuditError) as exc_info:
        await audit_url("https://slow-site.example")
    assert exc_info.value.status_code == 504


# ---------- failure case 3: non-HTML response ----------

@pytest.mark.asyncio
@respx.mock
async def test_audit_url_rejects_non_html_response():
    respx.get("https://api.example.com/data.json").mock(
        return_value=httpx.Response(
            200,
            headers={"content-type": "application/json"},
            json={"ok": True},
        )
    )

    with pytest.raises(AuditError) as exc_info:
        await audit_url("https://api.example.com/data.json")
    assert exc_info.value.status_code == 422


# ---------- bonus: a full successful fetch, end to end ----------

@pytest.mark.asyncio
@respx.mock
async def test_audit_url_full_success():
    respx.get("https://good-site.example").mock(
        return_value=httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text=SAMPLE_HTML,
        )
    )

    result = await audit_url("https://good-site.example")

    assert result["status_code"] == 200
    assert result["title"] == "Welcome to Acme"
    assert result["h1_count"] == 1
    assert result["response_time_ms"] >= 0
