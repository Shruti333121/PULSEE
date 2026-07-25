# Page Pulse

A small tool that audits any URL and reports basic on-page health signals:
HTTP status, response time, title, meta description, H1 count, images
missing alt text, and word count.

Built for the Digital Heroes SDE qualification task.

**Live demo:** _add your deployed URL here after deploying_
**Repo:** _add your GitHub URL here_

---

## Setup

Requires Python 3.10+.

```bash
git clone <your-repo-url>
cd page-pulse
python3 -m venv venv
source venv/bin/activate      # Windows: venv\Scripts\activate
pip install -r requirements.txt

uvicorn app.main:app --reload
```

Open `http://localhost:8000` — the FastAPI app serves both the API and
the frontend, so there's nothing else to run.

### Running the tests

```bash
pytest tests/ -v
```

7 tests: parsing happy path, one edge case (page with no title/meta/images),
and four failure-mode tests (bad URL scheme, missing domain, timeout,
non-HTML response) — plus a full mocked end-to-end success case. Network
calls are mocked with `respx`, so the suite doesn't depend on internet
access or any specific live site staying up.

---

## API contract

### `POST /api/audit`

**Request**
```json
{ "url": "https://example.com" }
```

**Response — `200 OK`**
```json
{
  "url": "https://example.com",
  "status_code": 200,
  "response_time_ms": 143.2,
  "title": "Example Domain",
  "meta_description": null,
  "h1_count": 1,
  "total_images": 0,
  "images_missing_alt": 0,
  "word_count": 28
}
```

**Error responses** — always `{ "detail": "<human-readable message>" }`

| Status | When |
|---|---|
| `400` | URL is malformed (no scheme, no domain) |
| `422` | The response wasn't HTML (e.g. hit a JSON API by mistake) |
| `502` | Could not connect (DNS failure, connection refused) |
| `504` | The target site didn't respond within 10 seconds |

Note: `status_code` in a *successful* audit reflects whatever the
**target** page returned (a working audit of a page that 404s still
returns `200` from Page Pulse itself, with `status_code: 404` inside the
report) — that's a feature, not a bug, since "this page 404s" is exactly
the kind of thing an audit tool should surface rather than hide.

### `GET /api/health`
Returns `{ "status": "ok" }`. Used for deploy-platform health checks.

---

## Design decisions

**1. Split fetching from parsing (`auditor.py` vs `main.py`).**
`_extract_report_fields()` is a pure function — HTML string in, dict out,
no network. That's what makes the parsing tests fast and independent of
network flakiness, and it means the FastAPI layer stays a thin adapter
(validate request → call auditor → shape response) instead of a place
where business logic and I/O get tangled together.

**2. One error type (`AuditError`) instead of letting exceptions leak.**
Every failure mode inside `audit_url` — bad URL, timeout, connection
refused, wrong content-type — gets normalized into an `AuditError` with
an HTTP status code attached. The API route then has exactly one
`except` block. Without this, the route would need to know about
`httpx.TimeoutException`, `httpx.ConnectError`, `ValueError`, etc.
directly, which leaks the HTTP layer's concerns into the fetching layer
and makes it easy to miss a case.

**3. Word count and "successful audit" both defined generously on purpose.**
Word count only counts `<body>` text (title/meta excluded, script/style
stripped) so it reflects what a reader would actually see. And a target
page returning a 404 or 500 is still a *successful* Page Pulse audit —
Page Pulse's job is to report on the page's health, and "it 404s" is a
health finding, not a Page Pulse failure. Page Pulse only errors out when
it genuinely can't produce a report at all (can't reach the URL, or the
response isn't HTML to parse in the first place).

---

## What I'd change with another day

Right now the audit is a single synchronous fetch — one URL, one shot,
10-second timeout. Given more time I'd add a small in-memory cache
(same URL audited twice in a minute shouldn't re-fetch), and a
Lighthouse-style score summary (0–100) on top of the raw fields, since
right now the user has to interpret each number themselves.

---

## AI usage note

I used [Claude / ChatGPT — fill in which] to scaffold the FastAPI
project structure and get a first pass at the HTML-parsing logic. I
rewrote the error-handling strategy (the single `AuditError` type) after
the first draft handled each `httpx` exception inline in the route,
which duplicated logic and would've been easy to get inconsistent as
more failure cases got added. I also changed the word-count logic after
the first version counted `<title>` text as page content, which
overstated word counts on pages with long titles. All test cases and
the specific error-message wording are my own.
