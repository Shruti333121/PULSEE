"""
Page Pulse - a small web tool that audits any URL.

Built for the Digital Heroes SDE qualification task (Task A + B).
"""
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from pydantic import BaseModel, field_validator

from app.auditor import audit_url, AuditError

app = FastAPI(
    title="Page Pulse API",
    description="Audits a URL and returns basic on-page health signals.",
    version="1.0.0",
)

# Wide-open CORS: this is a public demo tool with no auth/session state,
# so there's no sensitive data a stricter policy would be protecting.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class AuditRequest(BaseModel):
    url: str

    @field_validator("url")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("URL cannot be empty")
        return v


class AuditResponse(BaseModel):
    url: str
    status_code: int
    response_time_ms: float
    title: str | None
    meta_description: str | None
    h1_count: int
    total_images: int
    images_missing_alt: int
    word_count: int


@app.post("/api/audit", response_model=AuditResponse)
async def audit(payload: AuditRequest) -> AuditResponse:
    try:
        result = await audit_url(payload.url)
    except AuditError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return AuditResponse(**result)


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok"}


# Serve the frontend as static files, so the whole thing is one deployable app.
app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
async def index() -> FileResponse:
    return FileResponse("static/index.html")
