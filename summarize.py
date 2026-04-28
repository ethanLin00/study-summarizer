#!/usr/bin/env python3
"""
Study Notes Summarizer — CLI entrypoint.

Usage:
    python summarize.py --input notes.pdf --subject "Abstract Algebra" --output ./outputs/
    python summarize.py --input notes.pdf --stream
"""

import sys
import os
from pathlib import Path

# Allow importing backend modules without installing them
sys.path.insert(0, str(Path(__file__).parent / "backend"))

import click
from dotenv import load_dotenv
import anthropic

load_dotenv()

from pdf_parser import extract_pages, split_into_sections, chunk_section, get_document_preview, PDFParseError
from subject_detect import detect_subject, KNOWN_SUBJECTS
from summarizer import summarize_section_streaming, synthesize_big_picture


def _save_output(content: str, pdf_path: str, output_dir: str) -> Path:
    """Save summary markdown to the output directory."""
    stem = Path(pdf_path).stem
    out_dir = Path(output_dir) / stem
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "summary.md"
    out_file.write_text(content, encoding="utf-8")
    return out_file


def _progress(msg: str) -> None:
    click.echo(click.style(f"  ▸ {msg}", fg="cyan"), err=True)


@click.command()
@click.option(
    "--input", "-i", "input_path",
    required=True,
    type=click.Path(exists=True, readable=True),
    help="Path to PDF file.",
)
@click.option(
    "--subject", "-s",
    default=None,
    help="Override subject detection. E.g. 'Abstract Algebra'.",
)
@click.option(
    "--output", "-o",
    default="./outputs/",
    show_default=True,
    help="Directory to save the markdown summary.",
)
@click.option(
    "--stream",
    is_flag=True,
    default=False,
    help="Print the summary in real time as Claude generates it.",
)
@click.option(
    "--no-save",
    is_flag=True,
    default=False,
    help="Don't save output to disk (print only).",
)
def main(input_path: str, subject: str | None, output: str, stream: bool, no_save: bool):
    """Summarize STEM lecture notes from a PDF using Claude."""

    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        click.echo(
            click.style("Error: ANTHROPIC_API_KEY not set. Add it to .env or export it.", fg="red"),
            err=True,
        )
        sys.exit(1)

    client = anthropic.Anthropic(api_key=api_key)

    # ── 1. Parse PDF ────────────────────────────────────────────────────────

    click.echo(click.style(f"\n📄 Parsing: {input_path}", bold=True))
    try:
        pages = extract_pages(input_path)
    except PDFParseError as exc:
        click.echo(click.style(f"Error: {exc}", fg="red"), err=True)
        sys.exit(1)

    scanned = sum(1 for p in pages if p.is_scanned)
    readable = len(pages) - scanned
    _progress(f"{len(pages)} pages — {readable} readable, {scanned} scanned")

    sections = split_into_sections(pages)
    _progress(f"Detected {len(sections)} section(s): {[s.title[:40] for s in sections]}")

    # ── 2. Detect subject ───────────────────────────────────────────────────

    if subject and subject != "Auto-detect":
        detected_subject = subject
        _progress(f"Using provided subject: {detected_subject}")
    else:
        _progress("Detecting subject from content…")
        preview = get_document_preview(pages)
        result = detect_subject(preview, client)
        detected_subject = result["subject"]
        _progress(
            f"Detected: {detected_subject} "
            f"(confidence: {result.get('confidence', '?')}) — {result.get('reasoning', '')}"
        )

    click.echo(click.style(f"\n📚 Subject: {detected_subject}", bold=True, fg="green"))

    # ── 3. Summarize each section ────────────────────────────────────────────

    full_summary_parts: list[str] = []
    section_name_and_summary: list[tuple[str, str]] = []

    for idx, section in enumerate(sections, 1):
        click.echo(
            click.style(
                f"\n✍  Section {idx}/{len(sections)}: {section.title} "
                f"(pp. {section.page_start}–{section.page_end})",
                bold=True,
            )
        )

        # Split large sections into chunks
        chunks = chunk_section(section)
        section_text_parts: list[str] = []

        for chunk_idx, chunk_text in enumerate(chunks, 1):
            if len(chunks) > 1:
                _progress(f"Chunk {chunk_idx}/{len(chunks)}")

            section_title = (
                section.title if len(chunks) == 1
                else f"{section.title} (part {chunk_idx}/{len(chunks)})"
            )

            chunk_summary_buf: list[str] = []

            for token in summarize_section_streaming(
                section_title=section_title,
                page_start=section.page_start,
                page_end=section.page_end,
                subject=detected_subject,
                content=chunk_text,
                client=client,
            ):
                chunk_summary_buf.append(token)
                if stream:
                    print(token, end="", flush=True)

            section_text_parts.append("".join(chunk_summary_buf))

        section_summary = "\n\n".join(section_text_parts)
        if stream and len(chunks) == 1:
            print()  # newline after streaming section

        full_summary_parts.append(f"# {section.title}\n\n{section_summary}")
        section_name_and_summary.append((section.title, section_summary))

    # ── 4. Global Big Picture (if multiple sections) ─────────────────────────

    if len(sections) > 1:
        click.echo(click.style("\n🔭 Generating Global Big Picture…", bold=True))
        big_picture_buf: list[str] = []

        for token in synthesize_big_picture(
            subject=detected_subject,
            section_titles_and_summaries=section_name_and_summary,
            client=client,
        ):
            big_picture_buf.append(token)
            if stream:
                print(token, end="", flush=True)

        if stream:
            print()

        full_summary_parts.insert(0, "".join(big_picture_buf))

    # ── 5. Assemble and save ─────────────────────────────────────────────────

    header = (
        f"# Study Summary — {Path(input_path).stem}\n\n"
        f"**Subject:** {detected_subject}  \n"
        f"**Pages:** {pages[0].page_num}–{pages[-1].page_num}  \n"
        f"**Sections:** {len(sections)}\n\n---\n\n"
    )
    full_summary = header + "\n\n---\n\n".join(full_summary_parts)

    if not stream:
        # Print full summary (non-streaming mode)
        click.echo("\n" + full_summary)

    if not no_save:
        out_file = _save_output(full_summary, input_path, output)
        click.echo(click.style(f"\n✅ Saved to: {out_file}", fg="green", bold=True))
    else:
        click.echo(click.style("\n✅ Done (not saved).", fg="green", bold=True))


if __name__ == "__main__":
    main()
