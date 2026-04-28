"""
FastAPI backend for the Study Summarizer web app.

Endpoints:
    POST /api/detect-subject   — detect subject from uploaded PDF
    POST /api/summarize        — stream summary as SSE
    POST /api/export-pdf       — convert markdown to PDF (uses browser print fallback)

Run with:
    uvicorn main:app --reload --port 8000
"""

import json
import os
import tempfile
import shutil
from pathlib import Path
from typing import AsyncGenerator

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
import anthropic

load_dotenv()

from pdf_parser import (
    extract_pages,
    split_into_sections,
    chunk_section,
    get_document_preview,
    PDFParseError,
)
from subject_detect import detect_subject, KNOWN_SUBJECTS
from summarizer import summarize_section_async, synthesize_big_picture_async

# ── App setup ─────────────────────────────────────────────────────────────────

app = FastAPI(title="Study Summarizer API", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve frontend build if it exists (production mode)
FRONTEND_DIST = Path(__file__).parent.parent / "frontend" / "dist"
if FRONTEND_DIST.exists():
    app.mount("/assets", StaticFiles(directory=str(FRONTEND_DIST / "assets")), name="assets")

# Outputs folder
OUTPUTS_DIR = Path(__file__).parent.parent / "outputs"
OUTPUTS_DIR.mkdir(exist_ok=True)

# ── Anthropic clients ─────────────────────────────────────────────────────────

def get_sync_client() -> anthropic.Anthropic:
    key = os.getenv("ANTHROPIC_API_KEY")
    if not key:
        raise HTTPException(status_code=500, detail="ANTHROPIC_API_KEY not configured.")
    return anthropic.Anthropic(api_key=key)


def get_async_client() -> anthropic.AsyncAnthropic:
    key = os.getenv("ANTHROPIC_API_KEY")
    if not key:
        raise HTTPException(status_code=500, detail="ANTHROPIC_API_KEY not configured.")
    return anthropic.AsyncAnthropic(api_key=key)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _sse(event_type: str, data: dict) -> str:
    """Format a Server-Sent Event line."""
    return f"data: {json.dumps({'type': event_type, **data})}\n\n"


async def _stream_summary(
    pdf_bytes: bytes,
    filename: str,
    subject_override: str | None,
) -> AsyncGenerator[str, None]:
    """
    Full pipeline: parse → detect → summarize (streaming SSE).
    Yields SSE-formatted strings.
    """
    async_client = get_async_client()
    sync_client = get_sync_client()

    # Write PDF to temp file for fitz
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(pdf_bytes)
        tmp_path = tmp.name

    try:
        # ── Parse ──────────────────────────────────────────────────────────
        yield _sse("progress", {"message": "Parsing PDF…", "step": 1, "total": 4})

        try:
            pages = extract_pages(tmp_path)
        except PDFParseError as exc:
            yield _sse("error", {"message": str(exc)})
            return

        sections = split_into_sections(pages)
        scanned = sum(1 for p in pages if p.is_scanned)

        yield _sse("parsed", {
            "pages": len(pages),
            "scanned": scanned,
            "sections": [{"title": s.title, "pages": f"{s.page_start}–{s.page_end}"} for s in sections],
        })

        # ── Detect subject ─────────────────────────────────────────────────
        yield _sse("progress", {"message": "Detecting subject…", "step": 2, "total": 4})

        if subject_override and subject_override != "Auto-detect":
            subject = subject_override
        else:
            preview = get_document_preview(pages)
            result = detect_subject(preview, sync_client)
            subject = result["subject"]

        yield _sse("subject", {"subject": subject})

        # ── Summarize each section ─────────────────────────────────────────
        yield _sse("progress", {
            "message": f"Summarizing {len(sections)} section(s)…",
            "step": 3,
            "total": 4,
        })

        # Collect for Big Picture synthesis
        section_summaries: list[tuple[str, str]] = []
        full_parts: list[str] = []

        for idx, section in enumerate(sections):
            yield _sse("section_start", {
                "index": idx,
                "title": section.title,
                "pages": f"{section.page_start}–{section.page_end}",
            })

            chunks = chunk_section(section)
            section_buf: list[str] = []

            for chunk_idx, chunk_text in enumerate(chunks):
                chunk_title = (
                    section.title if len(chunks) == 1
                    else f"{section.title} (part {chunk_idx + 1}/{len(chunks)})"
                )

                async for token in summarize_section_async(
                    section_title=chunk_title,
                    page_start=section.page_start,
                    page_end=section.page_end,
                    subject=subject,
                    content=chunk_text,
                    client=async_client,
                ):
                    section_buf.append(token)
                    yield _sse("token", {"text": token, "section": idx})

            section_text = "".join(section_buf)
            section_summaries.append((section.title, section_text))
            full_parts.append(f"# {section.title}\n\n{section_text}")

            yield _sse("section_done", {"index": idx, "title": section.title})

        # ── Global Big Picture ─────────────────────────────────────────────
        if len(sections) > 1:
            yield _sse("progress", {
                "message": "Synthesizing Big Picture…",
                "step": 4,
                "total": 4,
            })
            yield _sse("section_start", {"index": -1, "title": "Global Big Picture", "pages": ""})

            big_buf: list[str] = []
            async for token in synthesize_big_picture_async(subject, section_summaries, async_client):
                big_buf.append(token)
                yield _sse("token", {"text": token, "section": -1})

            big_picture = "".join(big_buf)
            full_parts.insert(0, big_picture)
            yield _sse("section_done", {"index": -1, "title": "Global Big Picture"})

        # ── Save to disk ───────────────────────────────────────────────────
        stem = Path(filename).stem
        out_dir = OUTPUTS_DIR / stem
        out_dir.mkdir(parents=True, exist_ok=True)

        header = (
            f"# Study Summary — {stem}\n\n"
            f"**Subject:** {subject}  \n"
            f"**Pages:** {pages[0].page_num}–{pages[-1].page_num}  \n"
            f"**Sections:** {len(sections)}\n\n---\n\n"
        )
        full_markdown = header + "\n\n---\n\n".join(full_parts)

        md_file = out_dir / "summary.md"
        md_file.write_text(full_markdown, encoding="utf-8")

        yield _sse("done", {
            "subject": subject,
            "saved_to": str(md_file),
            "sections": len(sections),
        })

    finally:
        os.unlink(tmp_path)


# ── Endpoints ─────────────────────────────────────────────────────────────────

@app.get("/api/subjects")
def list_subjects():
    """Return the list of recognized subjects for the frontend dropdown."""
    return {"subjects": ["Auto-detect"] + KNOWN_SUBJECTS}


@app.post("/api/detect-subject")
async def detect_subject_endpoint(file: UploadFile = File(...)):
    """Detect the subject of an uploaded PDF without summarizing."""
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")

    pdf_bytes = await file.read()
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(pdf_bytes)
        tmp_path = tmp.name

    try:
        pages = extract_pages(tmp_path)
        preview = get_document_preview(pages)
        result = detect_subject(preview, get_sync_client())
        return result
    except PDFParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    finally:
        os.unlink(tmp_path)


@app.post("/api/summarize")
async def summarize_endpoint(
    file: UploadFile = File(...),
    subject: str = Form("Auto-detect"),
):
    """
    Upload a PDF and stream the summary as Server-Sent Events.
    The frontend should read this with fetch() + ReadableStream.
    """
    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are accepted.")

    pdf_bytes = await file.read()
    if len(pdf_bytes) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    return StreamingResponse(
        _stream_summary(pdf_bytes, file.filename, subject),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # disable nginx buffering
        },
    )


@app.get("/api/outputs/{stem}/summary.md")
def download_markdown(stem: str):
    """Download a previously generated markdown summary."""
    md_file = OUTPUTS_DIR / stem / "summary.md"
    if not md_file.exists():
        raise HTTPException(status_code=404, detail="Summary not found.")
    return FileResponse(str(md_file), media_type="text/markdown", filename=f"{stem}_summary.md")


@app.get("/health")
def health():
    return {"status": "ok"}


# ── Serve frontend SPA (catch-all for React Router) ───────────────────────────

@app.get("/{full_path:path}")
def serve_spa(full_path: str):
    index = FRONTEND_DIST / "index.html"
    if index.exists():
        return FileResponse(str(index))
    return {"message": "Frontend not built. Run: cd frontend && npm run build"}
