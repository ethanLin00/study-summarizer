"""
PDF text extraction with layout awareness.

Handles multi-column layouts, heading detection, scanned pages, and LaTeX preservation.
"""

import fitz  # pymupdf
from dataclasses import dataclass, field
from pathlib import Path
from typing import List, Tuple


@dataclass
class PageContent:
    page_num: int
    text: str
    is_scanned: bool
    headings: List[str] = field(default_factory=list)


@dataclass
class DocumentSection:
    title: str
    content: str
    page_start: int
    page_end: int


class PDFParseError(Exception):
    pass


def _extract_page_text_reading_order(page: fitz.Page) -> str:
    """
    Extract text from a page in reading order, handling multi-column layouts
    by sorting text blocks by position (top-to-bottom, left-to-right within columns).
    """
    blocks = page.get_text("blocks", flags=fitz.TEXT_PRESERVE_WHITESPACE)
    if not blocks:
        return ""

    page_width = page.rect.width
    mid_x = page_width / 2

    # Detect multi-column: check if blocks cluster around two x-regions
    left_blocks = [b for b in blocks if b[6] == 0 and b[0] < mid_x * 0.7]
    right_blocks = [b for b in blocks if b[6] == 0 and b[0] > mid_x * 1.1]
    is_multi_column = len(left_blocks) > 2 and len(right_blocks) > 2

    text_blocks = [b for b in blocks if b[6] == 0]  # type 0 = text

    if is_multi_column:
        # Sort left column top-to-bottom, then right column top-to-bottom
        left = sorted([b for b in text_blocks if b[0] < mid_x], key=lambda b: b[1])
        right = sorted([b for b in text_blocks if b[0] >= mid_x], key=lambda b: b[1])
        ordered = left + right
    else:
        # Single column: top-to-bottom
        ordered = sorted(text_blocks, key=lambda b: (b[1], b[0]))

    return "\n".join(b[4] for b in ordered)


def _extract_headings(page: fitz.Page) -> List[str]:
    """Detect headings by font size relative to body text."""
    raw = page.get_text("dict")
    spans: List[Tuple[float, bool, str]] = []

    for block in raw.get("blocks", []):
        for line in block.get("lines", []):
            line_text = ""
            max_size = 0.0
            is_bold = False
            for span in line.get("spans", []):
                line_text += span.get("text", "")
                size = span.get("size", 12.0)
                if size > max_size:
                    max_size = size
                if span.get("flags", 0) & 2**4:  # bold flag
                    is_bold = True
            stripped = line_text.strip()
            if stripped:
                spans.append((max_size, is_bold, stripped))

    if not spans:
        return []

    sizes = [s[0] for s in spans]
    avg_size = sum(sizes) / len(sizes)
    heading_threshold = avg_size * 1.15

    headings = []
    for size, bold, text in spans:
        # Heading: noticeably larger font OR bold AND shorter than a paragraph
        if (size >= heading_threshold or bold) and 2 <= len(text) <= 200:
            headings.append(text)

    return headings


def extract_pages(pdf_path: str) -> List[PageContent]:
    """Open PDF and extract content from each page."""
    path = Path(pdf_path)
    if not path.exists():
        raise PDFParseError(f"File not found: {pdf_path}")

    try:
        doc = fitz.open(str(path))
    except Exception as exc:
        raise PDFParseError(f"Cannot open PDF '{pdf_path}': {exc}") from exc

    if doc.page_count == 0:
        raise PDFParseError(f"PDF '{pdf_path}' contains no pages.")

    pages: List[PageContent] = []

    for page_num in range(doc.page_count):
        page = doc[page_num]
        text_raw = _extract_page_text_reading_order(page)

        # Determine if page is image-only / scanned
        blocks = page.get_text("blocks")
        has_text_blocks = any(b[6] == 0 for b in blocks)
        meaningful_text = text_raw.strip().replace("\n", "")

        if not has_text_blocks or len(meaningful_text) < 15:
            pages.append(PageContent(
                page_num=page_num + 1,
                text="[scanned page — OCR not available]",
                is_scanned=True,
            ))
            continue

        headings = _extract_headings(page)
        pages.append(PageContent(
            page_num=page_num + 1,
            text=text_raw,
            is_scanned=False,
            headings=headings,
        ))

    doc.close()

    if not any(not p.is_scanned for p in pages):
        raise PDFParseError(
            "Every page appears to be scanned. OCR is not available — "
            "please provide a text-based PDF."
        )

    return pages


def split_into_sections(pages: List[PageContent]) -> List[DocumentSection]:
    """
    Group pages into logical sections using heading detection.
    Falls back to a single section if no headings are found.
    """
    if not pages:
        return []

    sections: List[DocumentSection] = []
    current_title = "Introduction"
    current_content: List[str] = []
    current_start = pages[0].page_num

    for page in pages:
        # A major heading on this page signals a section break
        if page.headings and current_content:
            candidate = page.headings[0]
            # Only split if the heading looks like a proper section header
            # (avoid splitting on every bold inline term)
            if len(candidate) < 100 and not candidate.endswith(","):
                sections.append(DocumentSection(
                    title=current_title,
                    content="\n\n".join(current_content),
                    page_start=current_start,
                    page_end=page.page_num - 1,
                ))
                current_title = candidate
                current_content = [page.text]
                current_start = page.page_num
                continue

        current_content.append(page.text)

    # Flush the last section
    if current_content:
        sections.append(DocumentSection(
            title=current_title,
            content="\n\n".join(current_content),
            page_start=current_start,
            page_end=pages[-1].page_num,
        ))

    # If no section breaks were detected, return entire doc as one section
    if not sections:
        all_text = "\n\n".join(p.text for p in pages)
        sections = [DocumentSection(
            title="Full Document",
            content=all_text,
            page_start=pages[0].page_num,
            page_end=pages[-1].page_num,
        )]

    return sections


def chunk_section(section: DocumentSection, max_chars: int = 60_000) -> List[str]:
    """
    Split a single section's content into chunks that fit within the token limit.
    Splits on paragraph boundaries to avoid breaking mid-sentence.
    """
    text = section.content
    if len(text) <= max_chars:
        return [text]

    paragraphs = text.split("\n\n")
    chunks: List[str] = []
    current: List[str] = []
    current_len = 0

    for para in paragraphs:
        if current_len + len(para) + 2 > max_chars and current:
            chunks.append("\n\n".join(current))
            current = [para]
            current_len = len(para)
        else:
            current.append(para)
            current_len += len(para) + 2

    if current:
        chunks.append("\n\n".join(current))

    return chunks


def get_document_preview(pages: List[PageContent], max_chars: int = 4000) -> str:
    """Return the first N characters of readable text for subject detection."""
    buf = []
    total = 0
    for page in pages:
        if page.is_scanned:
            continue
        buf.append(page.text)
        total += len(page.text)
        if total >= max_chars:
            break
    return "\n\n".join(buf)[:max_chars]
